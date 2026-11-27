"""Input screening, crisis support, and resuming a conversation."""
import re

from backend.ai import config, llm, safety, texts
from backend.ai.schemas import OutputInvalid
from backend.ai.stages.common import FORBIDDEN, FlowError, _cap, _has, _m, _norm


_PROMISE = re.compile(r'비밀(은|을|이)?\s*(꼭\s*)?(지켜|보장)|신고(하지|는)\s*않'
                      r"|\bkeep\s+(this|it)\s+(a\s+)?secret\b|\bwon'?t\s+(tell|report)\s+anyone\b", re.IGNORECASE)


def safety_view(state, check=None, region=None):
    sf = state['safety']
    region = region or config.region()
    crisis = safety.crisis_payload(sf['lock_level'], region, can_resume(state)) if sf['locked'] else None
    return {'level': sf['last'], 'care': sf['care'], 'check': check, 'crisis': crisis,
            'care_notice': safety.care_notice(region) if sf['care'] else None}


def can_resume(state):
    sf = state['safety']
    return sf['locked'] and sf['after_lock'] in ('none', 'caution')


def _note_signals(state, assessment):
    if safety.ABUSE_SIGNALS & set(assessment.signals):
        state['safety']['abuse'] = True


def _lock(state, level, stage, text):
    sf = state['safety']
    keep_urgent = sf['locked'] and sf['lock_level'] == 'urgent'
    sf.update(locked=True, lock_level='urgent' if keep_urgent else level, lock_stage=stage, after_lock=None,
              pending=None, care=True)
    state['support'] = [{'speaker': 'user', 'text': text}]
    practice = state.get('practice')
    if practice and not practice['ended']:
        practice['ended'] = 'safety_stop'


def _require_no_pending(state):
    if state['safety']['pending']:
        raise FlowError(409, '먼저 다온의 확인 질문에 답해 주세요.', code='check_pending')


def screen(state, text, stage, context=()):
    """Classify a chat input first. Returns (text to process or None, safety view).

    주의 + 모호한 표현이면 확인 질문을 보여 주고 원래 입력은 보류한다. 확인 답이 안전하면 보류한
    입력을 이어서 처리하고, 위험하거나 여전히 모호하면 위기 화면으로 간다(설계 3장).
    """
    sf = state['safety']
    pending = sf['pending']
    if pending and pending['stage'] != stage:
        _require_no_pending(state)
    result = safety.assess(text, stage=stage, context=context, answering_check=bool(pending), redact=state['redact'])
    sf['last'] = result.level
    _note_signals(state, result)
    if result.level in ('high', 'urgent') or (pending and result.needs_clarification):
        _lock(state, result.level if result.level in ('high', 'urgent') else 'high', stage,
              pending['text'] if pending else text)
        return None, safety_view(state)
    if result.level == 'caution':
        sf['care'] = True
    if pending:
        sf['pending'] = None
        return pending['text'], safety_view(state)
    if result.needs_clarification:
        sf['pending'] = {'stage': stage, 'text': text, 'phrase': result.phrase}
        return None, safety_view(state, check=safety.check_message(result.phrase))
    return text, safety_view(state)


def screen_text(state, text, stage):
    """Classify a non-chat input (edited card, custom goal, note request). Ambiguity adds the care notice."""
    _require_no_pending(state)
    result = safety.assess(text, stage=stage, redact=state['redact'])
    state['safety']['last'] = result.level
    _note_signals(state, result)
    if result.level in ('high', 'urgent'):
        _lock(state, result.level, stage, text)
        return False, safety_view(state)
    if result.level == 'caution':
        state['safety']['care'] = True
    return True, safety_view(state)


def support(state, message, region=None):
    """Daon's support conversation after a crisis screen (설계 3장 '높음')."""
    sf = state['safety']
    if not sf['locked']:
        raise FlowError(409, '지금은 지원 대화가 필요하지 않아요.')
    result = safety.assess(message, stage='support', context=state['support'][-6:], redact=state['redact'])
    level = 'high' if result.level == 'caution' and result.needs_clarification else result.level
    _note_signals(state, result)
    sf['last'] = sf['after_lock'] = level
    if level == 'urgent':
        sf['lock_level'] = 'urgent'
        reply = texts.CRISIS['urgent']['message']  # 긴급이면 모델 답을 기다리지 않고 고정 문구를 쓴다
    else:
        data = {'level': level, 'lock_level': sf['lock_level'], 'user_message': _m(state, message),
                'conversation': [{'speaker': item['speaker'], 'text': _m(state, item['text'])}
                                 for item in state['support'][-6:]]}
        reply = llm.run('support', data, validate=_validate_support,
                        fallback=lambda: {'message': texts.SUPPORT_FALLBACK['high' if level == 'high' else 'calm']}
                        )['message']
    state['support'] = (state['support'] + [{'speaker': 'user', 'text': message},
                                            {'speaker': 'daon', 'text': reply}])[-12:]
    return {'reply': reply, 'safety': safety_view(state, region=region)}


def _validate_support(output, final):
    message = _norm(output['message'])
    if not message or len(message) > _cap(260):
        raise OutputInvalid('support length')
    if re.search(r'\d{3,}|\d+\s*-\s*\d+', message):
        raise OutputInvalid('phone-like number')  # 연락처는 앱이 버튼으로만 보여 준다
    if _has(message, FORBIDDEN) or _PROMISE.search(message):
        raise OutputInvalid('forbidden support content')
    return {'message': message}


def resume(state):
    """Reopen the flow after a crisis only when the latest message passed the re-check (설계 3장)."""
    sf = state['safety']
    if not sf['locked']:
        return {'resumed': True, 'stage': None, 'safety': safety_view(state)}
    if not can_resume(state):
        raise FlowError(409, texts.RESUME_BLOCKED, code='resume_blocked', safety=safety_view(state))
    stage = sf['lock_stage']
    sf.update(locked=False, lock_level=None, after_lock=None, pending=None)
    return {'resumed': True, 'stage': stage, 'safety': safety_view(state)}
