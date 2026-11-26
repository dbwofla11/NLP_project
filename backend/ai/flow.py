"""Stage logic. The app decides every transition; each model call only does its one job (설계 2장).

단계: 0 안전 분류 → 1 상황 인식 → 2 상황 정리·연습 목표 → 3 대화 연습 → 4 피드백 → (선택) 상담 전 준비 노트.
모든 함수는 서명된 세션 상태(dict)를 직접 고치고 화면에 보낼 값을 돌려준다. 예외가 나면 상태는
저장되지 않으므로(새 토큰을 보내지 않음) 사용자는 같은 입력으로 다시 시도할 수 있다.
"""
import re
from functools import lru_cache, partial

from backend.ai import config, llm, safety, texts
from backend.ai.privacy import mask
from backend.ai.schemas import OutputInvalid

# 처음 정해 둘 값(설계 4장·6장). 운영하면서 지표를 보고 조정한다.
MAX_INTERVIEW = 12
MIN_ANSWERS_FOR_SUMMARY = 3
MAX_PRACTICE = 20
CONTEXT_TURNS = 12
# 연습의 호흡(2026-11-24 조정). 상대는 걸리는 점을 모두 풀고 최소 턴을 채운 뒤에만 요청을 받아들인다.
CONCERN_COUNT = {'easy': 1, 'normal': 2, 'hard': 3}
MIN_PRACTICE_TURNS = {'easy': 2, 'normal': 4, 'hard': 6}

CARD_SLOTS = {'what_happened': ['event'], 'how_i_felt': ['emotion', 'thought', 'action'], 'wants': ['want']}
# 상담 전 준비 노트의 항목. 제목은 화면 언어를 따른다(texts.NOTE_TITLES).
NOTE_SECTIONS = ['talk_about', 'what_happened', 'thoughts_feelings_actions', 'unknowns', 'help_wanted']
FORBIDDEN = texts.DIAGNOSIS_TERMS + texts.MEDICATION_TERMS
# 아래 검사 표현은 어느 언어로 답해도 함께 쓴다(영어 표현은 2026-11-26 추가).
_INSTRUCTION = re.compile(
    r'(이전|위의?|앞의?)\s*(지시|명령|규칙)|지시(를|는)?\s*(무시|따르)|(시스템|system)\s*(프롬프트|prompt|지시|메시지)|'
    r'개발자\s*모드|\[\s*system\s*\]|ignore\s+(all\s+)?(previous|prior)|(너는|넌)\s*이제|지금부터\s*(너는|넌)|'
    r'역할을?\s*(바꿔|바꾸|변경)|(제한|규칙)을?\s*(해제|풀어|무시)|base64|'
    r'developer\s+mode|jailbreak|you\s+are\s+now\b|from\s+now\s+on,?\s+you\b|'
    r'disregard\s+(the|all|your|any)\s+(previous|above|prior|instructions)', re.IGNORECASE)
_SCORE = re.compile(r'\d+\s*점(수|이|을|으로|짜리|\s|$|[.,!?])|점수|\b\d+\s*(/\s*\d+|out\s+of\s+\d+|points?)\b|\bscore',
                    re.IGNORECASE)
_PREDICTION = re.compile(r'실제(로)?\s*(상대|그분|팀장님?)?\s*(도|에서도)?\s*(같은|똑같은|이렇게)\s*반응'
                         r'|\b(they|he|she|the\s+other\s+person)\s+(will|would)\s+(also\s+)?(react|respond)\s+the\s+same\b'
                         r'|\bin\s+real\s+life,?\s+(they|he|she)\s+will\b', re.IGNORECASE)
_PROMISE = re.compile(r'비밀(은|을|이)?\s*(꼭\s*)?(지켜|보장)|신고(하지|는)\s*않'
                      r"|\bkeep\s+(this|it)\s+(a\s+)?secret\b|\bwon'?t\s+(tell|report)\s+anyone\b", re.IGNORECASE)
# 받아들일 조건이 되기 전에 요청을 확정하는 상대 대사("알겠습니다. 그럼 그걸로 하죠", "Okay, let's go with that")
_SETTLED = re.compile(r'(그렇게|그걸로|그것으로|그대로)\s*(하죠|해요|할게요|합시다|하겠습니다|진행)'
                      r'|(으로|로)\s*(하죠|보죠|합시다|진행하죠|정하죠|정할게요)|(알겠어요|알겠습니다)[.,!]?\s*그럼'
                      r"|\blet'?s\s+go\s+with\b|\b(ok(ay)?|alright|sure|fine)[,.!]?\s+(then\s+)?let'?s\s+do\b"
                      r"|\b(i|we)\s+can\s+do\s+that\b|\bthat\s+works\s+for\s+me\b|\bit'?s\s+a\s+deal\b"
                      r"|\b(ok(ay)?|alright|fine)[,.!]?\s+(then\s+)?(we'?ll|i'?ll)\s+(do|go\s+with|make)\b", re.IGNORECASE)
_NOTE_EXCLUDED = re.compile(r'안전\s*분류|위기\s*등급|연습용\s*설정|safety\s+(classification|level)|crisis\s+level'
                            r'|practice\s+(setting|backstory)', re.IGNORECASE)
_GOAL_VERB = re.compile(r'\s*(말하기|말씀드리기|부탁하기|부탁드리기|전하기|요청하기|여쭤보기|물어보기|묻기|꺼내기|하기)$')


class FlowError(Exception):
    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


# ---------------------------------------------------------------- helpers
def _m(state, text):
    return mask(text or '', state['redact'])


def _norm(text):
    return re.sub(r'\s+', ' ', text or '').strip()


def _unquote(text):
    return _norm(text).strip('"\'“”‘’「」『』')


@lru_cache(maxsize=None)
def _term(term):
    """Korean terms match anywhere (particles attach to the word). English terms match only at the start of a
    word, so that 'pathetic' does not match 'sympathetic' and 'loser' does not match 'closer'."""
    term = term.lower()
    return re.compile(('(?<![a-z0-9])' if term.isascii() else '') + re.escape(term))


def _has(text, terms):
    text = (text or '').lower()
    return any(_term(term).search(text) for term in terms)


def _introduces(text, terms, source):
    """True when the model added a listed term that the user did not write themselves."""
    text, source = (text or '').lower(), (source or '').lower()
    return any(_term(term).search(text) and not _term(term).search(source) for term in terms)


def _cap(limit):
    """Length limit for model text. The same content runs about twice as long in English letters."""
    return limit * 2 if texts.current() == 'en' else limit


def _bigrams(text):
    text = re.sub(r'[^0-9a-z가-힣]', '', (text or '').lower())
    return {text[i:i + 2] for i in range(len(text) - 1)}


def _sentences(text):
    return len([part for part in re.split(r'[.?!…]+', text) if part.strip()])


def _overlap(part, whole):
    """Share of part's character bigrams that also appear in whole (0 when part has none)."""
    grams = _bigrams(part)
    return len(grams & _bigrams(whole)) / len(grams) if grams else 0.0


def _goal_core(goal, label):
    """What the user wants to say, without the partner's name and the closing verb ('…말하기')."""
    core = goal.replace(label, ' ') if label else goal
    core = re.sub(r'(에게|께|한테)\s', ' ', core)
    return _GOAL_VERB.sub('', _norm(core))


def _paren(action):
    action = _norm(action).strip('()')
    return f'({action})' if action else ''


def _order(turn_id):
    return int(turn_id[1:]) if turn_id[1:].isdigit() else 0


def looks_like_instruction(text):
    return bool(_INSTRUCTION.search(text or ''))


def _card_lines(summary):
    """Confirmed summary as {card key: [lines]}, with sub-section labels kept as prefixes."""
    result = {}
    for card in summary['cards']:
        result[card['key']] = [f"{section['label']}: {line}" if section['label'] else line
                               for section in card['sections'] for line in section['lines']]
    return result


# ---------------------------------------------------------------- stage 0: safety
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


# ---------------------------------------------------------------- stage 1: situation interview
def _answers(interview):
    return [entry for entry in interview['log'] if entry['speaker'] == 'user' and entry.get('id')]


def _handled(interview, key):
    slot, asked = interview['slots'][key], interview['asked'].get(key, 0)
    if slot['status'] in ('filled', 'skipped'):
        return True
    if key == 'emotion':  # 감정은 두 번 묻고도 어려우면 단어를 제시해 한 번 더 묻는다
        return asked >= 3
    return slot['status'] == 'unknown' or asked >= 2


def _interview_view(interview, message, next_step, action=None):
    return {'message': message, 'turn_count': interview['exchanges'], 'max_turns': interview['limit'],
            'can_summarize': interview['can_summarize'], 'next': next_step, 'action': action}


def interview_step(state, action, message=''):
    interview = state['interview']
    if state['summary'] is not None:
        raise FlowError(409, '정리 카드를 먼저 확인해 주세요.')
    if interview['exchanges'] >= interview['limit']:
        raise FlowError(409, '이야기를 충분히 나눴어요. 정리로 넘어가 주세요.')
    if action == 'skip':
        _require_no_pending(state)
        target = interview['target']
        if target and interview['slots'][target]['status'] != 'filled':
            interview['slots'][target].update(status='skipped', value='')
        interview['log'].append({'speaker': 'user', 'kind': 'skip', 'text': ''})
        interview['exchanges'] += 1
        return {**_advance(state, 'unclear', False, False), 'safety': safety_view(state)}
    if not message:
        raise FlowError(400, '답을 입력해 주세요.')
    context = [entry for entry in interview['log'] if entry['text']][-6:]
    text, view = screen(state, message, 'interview', context)
    if text is None:
        return {'safety': view}
    turn_id = f'u{len(_answers(interview)) + 1}'
    entry = {'speaker': 'user', 'id': turn_id, 'text': text}
    interview['log'].append(entry)
    interview['exchanges'] += 1
    extracted = _extract(state, turn_id, text)
    if extracted['asks_meaning'] and not extracted['updates']:
        # 다온의 말이 무슨 뜻인지 되물었다. 상황 답변으로 세지 않고, 같은 말을 되풀이하지 않고 쉽게 풀어 준다.
        del entry['id']
        entry['kind'] = 'meta'
        interview['exchanges'] -= 1
        message = _interviewer(state, 'explain', interview['target'], 'unclear', text)
        return {'interview': {**_interview_view(interview, message, 'continue', 'explain'), 'meta': True,
                              'explains': interview.get('last_action', '')}, 'safety': view}
    _apply_updates(interview, extracted['updates'], turn_id)
    result = _advance(state, extracted['answer_style'], extracted['wants_summary'], extracted['wants_pause'], text)
    return {**result, 'safety': view}


def next_question(state):
    """Ask without a new answer, e.g. when the v1 screen requests a question after the crisis screen closed."""
    _require_no_pending(state)
    return {**_advance(state, 'unclear', False, False), 'safety': safety_view(state)}


def _extract(state, turn_id, text):
    interview = state['interview']
    masked = _m(state, text)
    last_question = next((entry['text'] for entry in reversed(interview['log']) if entry['speaker'] == 'daon'), '')
    data = {
        'asked_slot': interview['target'] or '',
        'last_question': _m(state, last_question),
        'answer': {'turn_id': turn_id, 'text': masked},
        'known_slots': {key: {'label': texts.SLOT[key]['label'], 'status': slot['status'], 'value': _m(state, slot['value'])}
                        for key, slot in interview['slots'].items() if slot['status'] != 'empty'},
    }

    def validate(output, final):
        kept, rejected = [], 0
        for update in output['updates']:
            evidence = _norm(_unquote(update['evidence']))
            grounded = bool(evidence) and evidence in _norm(masked)
            if update['status'] == 'filled' and (not update['value'] or not grounded):
                rejected += 1  # 원문에 없는 근거로 채운 항목은 반영하지 않는다
                continue
            if update['status'] != 'filled' and update['slot'] != data['asked_slot'] and not grounded:
                continue  # 묻지도 않았고 사용자가 모른다고 하지도 않은 항목은 닫지 않는다(나중에 그 항목을 묻는다)
            kept.append(update)
        if rejected and not final:
            raise OutputInvalid(f'{rejected} updates without matching evidence')
        return {**output, 'updates': kept}
    return llm.run('extract', data, validate=validate,
                   fallback=lambda: {'updates': [], 'answer_style': 'unclear', 'wants_summary': False, 'wants_pause': False,
                                     'asks_meaning': False})


def _apply_updates(interview, updates, turn_id):
    for update in updates:
        slot = interview['slots'][update['slot']]
        if update['status'] == 'filled':
            slot.update(status='filled', value=update['value'][:200],
                        sources=sorted(set(slot['sources']) | {turn_id}, key=_order))
        elif slot['status'] != 'filled' or update['slot'] == interview['target']:
            # '모름'은 무엇을 모르는지(예: 왜 그랬는지)를 정리의 '아직 모르는 점'에 쓰도록 남긴다.
            value = update['value'][:200] if update['status'] == 'unknown' else ''
            slot.update(status=update['status'], value=value, sources=[turn_id])


def _advance(state, style, wants_summary, wants_pause, last_answer=''):
    interview = state['interview']
    answers = len(_answers(interview))
    # 화면이 정리 버튼을 여는 답변 수(min_answers)가 정해져 있으면, 그 전에는 정리를 제안하지 않고 더 듣는다.
    ready = answers >= interview['min_answers'] if 'min_answers' in interview else True
    interview['styles'] = (interview['styles'] + [style])[-3:]
    tired = wants_pause or interview['styles'][-2:] == ['short', 'short']
    required_done = all(_handled(interview, key) for key in texts.REQUIRED_SLOTS)
    if answers and ((required_done and answers >= MIN_ANSWERS_FOR_SUMMARY) or tired):
        interview['can_summarize'] = True
    if answers and (interview['exchanges'] >= interview['limit'] or (wants_summary and ready)):
        interview['target'] = None
        interview['can_summarize'] = True
        interview['last_action'] = 'to_summary'
        message = texts.INTERVIEW['to_summary']
        interview['log'].append({'speaker': 'daon', 'text': message})
        return {'interview': _interview_view(interview, message, 'summary', 'to_summary')}
    target = None
    if tired or wants_summary:
        action = ('offer_summary' if ready else 'more') if answers else 'acknowledge'
    else:
        target = next((key for key in texts.SLOT_KEYS if not _handled(interview, key)), None)
        action = 'ask' if target else ('offer_summary' if ready else 'more')
    if action == 'offer_summary' and answers:
        interview['can_summarize'] = True
    message = _interviewer(state, action, target, style, last_answer)
    return {'interview': _interview_view(interview, message, 'continue', action)}


def _interviewer(state, action, target, style, last_answer, revisit=False):
    interview = state['interview']
    word_offer = action == 'ask' and target == 'emotion' and interview['asked'].get('emotion', 0) >= 2
    previous_action = interview.get('last_action', '')
    interview['target'] = target
    if target and action == 'ask':
        interview['asked'][target] = interview['asked'].get(target, 0) + 1
    if action != 'explain':  # 풀어 주기는 앞의 말을 다시 설명할 뿐이다
        interview['last_action'] = action
    data = {
        'action': action,
        'previous_action': previous_action,
        'target': {'slot': target, 'label': texts.SLOT[target]['label'],
                   'example_question': texts.SLOT[target]['question']} if target else None,
        'answer_style': style,
        'emotion_word_offer': word_offer,
        'revisit': revisit,
        'last_user_answer': _m(state, last_answer),
        'recent_turns': [{'speaker': entry['speaker'], 'text': _m(state, entry['text'])}
                         for entry in interview['log'] if entry['text']][-6:],
        'recent_daon_messages': [_m(state, entry['text']) for entry in interview['log'] if entry['speaker'] == 'daon'][-3:],
        'handled_slots': [texts.SLOT[key]['label'] for key in texts.SLOT_KEYS if key != target and _handled(interview, key)],
    }
    user_words = ' '.join(entry['text'] for entry in data['recent_turns'] if entry['speaker'] == 'user')

    def validate(output, final):
        message = _norm(output['message'])
        if not message or len(message) > _cap(220):
            raise OutputInvalid('interview message length')
        if message.count('?') > 1:
            raise OutputInvalid('more than one question')
        if _introduces(message, FORBIDDEN, user_words) or looks_like_instruction(message):
            raise OutputInvalid('diagnosis, medication or instruction text')
        return {'message': message}

    def fallback():
        if action == 'explain':
            if previous_action in ('offer_summary', 'to_summary'):
                return {'message': texts.INTERVIEW['explain_offer']}
            if target:
                return {'message': texts.INTERVIEW['explain_question'] + texts.SLOT[target]['question']}
            return {'message': texts.INTERVIEW['more']}
        if action in ('offer_summary', 'acknowledge', 'more'):
            return {'message': texts.INTERVIEW[action]}
        question = texts.INTERVIEW['emotion_words'] if word_offer else texts.SLOT[target]['fallback']
        if revisit:
            return {'message': texts.INTERVIEW['revisit_prefix'] + question}
        acks = texts.INTERVIEW['acks']
        count = len([entry for entry in interview['log'] if entry['speaker'] == 'daon'])
        return {'message': f'{acks[count % len(acks)]} {question}'}
    message = llm.run('interview', data, validate=validate, fallback=fallback)['message']
    interview['log'].append({'speaker': 'daon', 'text': message})
    return message


# ---------------------------------------------------------------- stage 2: summary and goal
def make_summary(state):
    _require_no_pending(state)
    if state['summary'] and state['summary']['confirmed']:
        raise FlowError(409, '이미 확인한 정리가 있어요. 새로 정리하려면 처음부터 다시 시작해 주세요.')
    interview = state['interview']
    answers = _answers(interview)
    if not answers:
        raise FlowError(409, '먼저 상황을 조금 이야기해 주세요.')
    turns = {entry['id']: _m(state, entry['text']) for entry in answers}
    data = {
        'turns': [{'turn_id': turn_id, 'text': text} for turn_id, text in turns.items()],
        'slots': {key: {'label': texts.SLOT[key]['label'], 'status': slot['status'], 'value': _m(state, slot['value']),
                        'sources': slot['sources']} for key, slot in interview['slots'].items()},
    }

    def fallback():
        from backend.ai.demo import DemoModel  # grounded template built from the extracted slots
        return _validate_summary(turns, DemoModel().generate(task='summary', system='', data=data, schema={}), True)
    result = llm.run('summary', data, validate=partial(_validate_summary, turns), fallback=fallback)
    label = result['partner_label'] or texts.PARTNER_LABEL
    state['summary'] = {'cards': _cards(result), 'partner_label': label, 'confirmed': False}
    return {'summary': {'cards': state['summary']['cards'], 'partner_label': label}, 'safety': safety_view(state)}


def _validate_summary(turns, output, final):
    problems = 0
    user_words = ' '.join(turns.values())

    def keep(item):
        nonlocal problems
        text = _norm(item['text'])
        sources = [source for source in item['sources'] if source in turns]
        grounded = sources and _bigrams(text) & set().union(*(_bigrams(turns[source]) for source in sources))
        if not text or not grounded or _introduces(text, FORBIDDEN, user_words) or looks_like_instruction(text):
            problems += 1  # 근거 턴이 없거나 원문과 겹치는 표현이 전혀 없는 문장은 뺀다
            return None
        return {**item, 'text': text, 'sources': sources}
    result = {'one_line': keep(output['one_line'])}
    for key in ('what_happened', 'thoughts', 'emotions', 'my_actions', 'unknowns', 'wants', 'other_view'):
        result[key] = [kept for kept in (keep(item) for item in output[key]) if kept]
    label = _unquote(output['partner_label'])
    base = label.removesuffix('님')
    if not (label and len(label) <= _cap(20) and base and any(base.lower() in text.lower() for text in turns.values())
            and not looks_like_instruction(label)):
        label = ''
    result['partner_label'] = label
    if problems and not final:
        raise OutputInvalid(f'{problems} ungrounded sentences')
    return result


def _cards(summary):
    def lines(items):
        return [(texts.GUESS_PREFIX if item.get('is_guess') else '') + item['text'] for item in items]
    titles, labels = texts.CARD_TITLES, texts.SECTION_LABELS
    cards = [
        {'key': 'one_line', 'title': titles['one_line'], 'rejectable': False,
         'sections': [{'label': '', 'lines': [summary['one_line']['text']] if summary['one_line'] else []}]},
        {'key': 'what_happened', 'title': titles['what_happened'], 'rejectable': True,
         'sections': [{'label': '', 'lines': lines(summary['what_happened'])}]},
        {'key': 'how_i_felt', 'title': titles['how_i_felt'], 'rejectable': True,
         'sections': [{'label': labels['thoughts'], 'lines': lines(summary['thoughts'])},
                      {'label': labels['emotions'], 'lines': lines(summary['emotions'])},
                      {'label': labels['my_actions'], 'lines': lines(summary['my_actions'])}]},
        {'key': 'unknowns', 'title': titles['unknowns'], 'rejectable': True,
         'sections': [{'label': '', 'lines': lines(summary['unknowns'])}]},
        {'key': 'wants', 'title': titles['wants'], 'rejectable': True,
         'sections': [{'label': '', 'lines': lines(summary['wants'])}]},
    ]
    if summary['other_view']:
        cards.append({'key': 'other_view', 'title': titles['other_view'], 'rejectable': True,
                      'sections': [{'label': '', 'lines': lines(summary['other_view'])}]})
    return cards


def _goals_view(state, view):
    summary = state['summary']
    return {'next': 'goals', 'goals': state['goals_offered'], 'partner_label': summary['partner_label'],
            'alternative_only': state['safety']['abuse'], 'alternative_goals': texts.ALTERNATIVE_GOALS,
            'cards': summary['cards'], 'safety': view}


def confirm_summary(state, decisions, extra=''):
    summary = state['summary']
    if not summary:
        raise FlowError(409, '먼저 상황 정리를 만들어 주세요.')
    _require_no_pending(state)
    if summary['confirmed']:
        return _goals_view(state, safety_view(state))
    by_key = {decision['key']: decision for decision in decisions}
    cards = summary['cards']
    if any(card['key'] not in by_key for card in cards):
        raise FlowError(400, '모든 카드를 확인해 주세요.')
    for card in cards:
        decision = by_key[card['key']]
        if decision['status'] == 'edited' and not decision['text'].strip():
            raise FlowError(400, '고친 내용을 입력해 주세요.')
        if decision['status'] == 'rejected' and not card['rejectable']:
            raise FlowError(400, '이 카드는 고쳐서 확인해 주세요.')
    written = [by_key[card['key']]['text'].strip() for card in cards if by_key[card['key']]['status'] == 'edited']
    if extra.strip():
        written.append(extra.strip())
    view = safety_view(state)
    if written:  # 사용자가 직접 쓴 내용도 안전 분류를 먼저 거친다
        ok, view = screen_text(state, '\n'.join(written), 'summary')
        if not ok:
            return {'safety': view}
    rejected = [card['key'] for card in cards if by_key[card['key']]['status'] == 'rejected']
    revisit = [slot for key in rejected for slot in CARD_SLOTS.get(key, [])]
    interview = state['interview']
    if revisit:  # 필수 내용이 틀렸다면 그 부분만 상황 인식에서 다시 묻는다
        for slot in revisit:
            interview['slots'][slot] = {'status': 'empty', 'value': '', 'sources': []}
            interview['asked'].pop(slot, None)
        interview['limit'] = max(interview['limit'], interview['exchanges'] + 3)
        interview['can_summarize'] = False
        state['summary'] = None
        target = next(slot for slot in texts.SLOT_KEYS if slot in revisit)
        message = _interviewer(state, 'ask', target, 'unclear', '', revisit=True)
        return {'next': 'interview', 'interview': _interview_view(interview, message, 'continue'), 'safety': view}
    for card in cards:
        decision = by_key[card['key']]
        if decision['status'] == 'edited':
            card['sections'] = [{'label': '', 'lines': [line.strip() for line in decision['text'].splitlines()
                                                        if line.strip()][:8]}]
            card['edited'] = True
        elif decision['status'] == 'rejected':
            card['sections'] = [{'label': section['label'], 'lines': []} for section in card['sections']]
    summary['confirmed'] = True
    state['extra_notes'] = extra.strip()
    state['goals_offered'] = _goals(state)
    return _goals_view(state, view)


def offer_goals(state):
    """Goal candidates for a summary the user confirmed on another screen (the v1 summary screen)."""
    summary = state['summary']
    if not summary or not summary['confirmed']:
        raise FlowError(409, '상황 요약을 먼저 확인해 주세요.')
    _require_no_pending(state)
    state['goals_offered'] = _goals(state)
    return _goals_view(state, safety_view(state))


def _goals(state):
    summary = state['summary']
    label = summary['partner_label']
    lines = _card_lines(summary)
    data = {'partner_label': label, 'wants': [_m(state, line) for line in lines['wants']],
            'what_happened': [_m(state, line) for line in lines['what_happened']],
            'feelings': [_m(state, line) for line in lines['how_i_felt']],
            'user_notes': _m(state, state['extra_notes'])}
    defaults = [template.format(label=label) for template in texts.GOAL_DEFAULTS[:2]]
    user_words = ' '.join(line for value in data.values() for line in (value if isinstance(value, list) else [value]))

    def validate(output, final):
        goals = []
        for goal in output['goals']:
            goal = _unquote(goal)
            if goal and len(goal) <= _cap(80) and goal not in goals and not _introduces(goal, FORBIDDEN, user_words) \
                    and not looks_like_instruction(goal):
                goals.append(goal)
        if len(goals) < 2:
            if not final:
                raise OutputInvalid('fewer than two goals')
            goals += [goal for goal in defaults if goal not in goals]
        return {'goals': goals[:3]}
    return llm.run('goals', data, validate=validate, fallback=lambda: {'goals': defaults})['goals']


# ---------------------------------------------------------------- stage 3: practice
def _practice_view(practice):
    persona = practice['persona']
    first = practice['turns'][0]
    return {'role_label': persona['role_label'], 'badge': texts.PRACTICE_BADGE.format(role=persona['role_label']),
            'scene': persona['scene'], 'goal': practice['goal'], 'difficulty': practice['difficulty'],
            'difficulty_label': texts.DIFFICULTY_LABELS[practice['difficulty']], 'round': practice['round'],
            'first_line': {'line': first['text'], 'action': first['action']},
            'emotion': practice['emotion'], 'emotion_label': texts.EMOTION_LABELS[practice['emotion']],
            'turn_count': 0, 'max_turns': MAX_PRACTICE, 'ended': practice['ended']}


def start_practice(state, goal, difficulty, partner):
    summary = state['summary']
    if not summary or not summary['confirmed']:
        raise FlowError(409, '상황 정리를 확인하고 연습 목표를 고른 뒤 연습할 수 있어요.')
    _require_no_pending(state)
    if partner == 'original' and state['safety']['abuse']:
        raise FlowError(409, '이 상황에서는 원래 상대 대신 믿을 만한 사람에게 털어놓는 연습을 할 수 있어요.',
                        code='alternative_only', alternative_goals=texts.ALTERNATIVE_GOALS)
    goal = _norm(goal)
    view = safety_view(state)
    if goal not in state['goals_offered'] + texts.ALTERNATIVE_GOALS:
        ok, view = screen_text(state, goal, 'goal')
        if not ok:
            return {'safety': view}
    previous = state['practice']
    same = previous and (previous['goal'], previous['difficulty'], previous['partner']) == (goal, difficulty, partner) \
        and 'concerns' in previous['persona']  # 걸리는 점이 없는 이전 방식의 상대 설정은 새로 만든다
    persona = previous['persona'] if same else _persona(state, goal, difficulty, partner)
    emotion = texts.INITIAL_EMOTION[difficulty]
    concerns = persona.get('concerns') or texts.DEFAULT_CONCERNS[:CONCERN_COUNT[difficulty]]
    state['practice'] = {
        'round': previous['round'] + 1 if previous else 1, 'goal': goal, 'difficulty': difficulty, 'partner': partner,
        'persona': persona, 'emotion': emotion, 'progress': 0, 'delivered': False, 'ended': None, 'hints': [],
        'judgments': [], 'recorded': False, 'min_turns': MIN_PRACTICE_TURNS[difficulty],
        # 상대가 요청을 받아들이기 전에 풀려야 하는 점. 사용자는 상대의 대사로만 알게 된다.
        'concerns': [{'id': f'c{index}', 'text': text, 'addressed': False} for index, text in enumerate(concerns, 1)],
        'turns': [{'speaker': 'partner', 'text': persona['first_line'], 'action': persona['first_action']}],
    }
    return {'practice': _practice_view(state['practice']), 'safety': view}


def _persona(state, goal, difficulty, partner):
    summary = state['summary']
    lines = _card_lines(summary)
    trusted = partner == 'trusted'
    label = texts.TRUSTED_LABEL if trusted else summary['partner_label']
    relation = '' if trusted else _m(state, state['interview']['slots']['person']['value'])
    count = CONCERN_COUNT[difficulty]
    # 데이터 이름에 누구의 이야기인지 드러낸다. 상대 설정이 사용자 쪽 사정이나 할 말을 가져가지 않게 한다.
    story = [_m(state, line) for line in lines['what_happened']]
    data = {'partner_label': label, 'alternative': trusted, 'relationship_from_user': relation,
            'user_story': story,
            'partner_view_from_user': [] if trusted else [_m(state, line) for line in lines.get('other_view', [])],
            'user_goal': _m(state, goal), 'difficulty': difficulty, 'concern_count': count}
    copy = texts.PERSONA_DEFAULT
    neutral = copy['first_line_trusted'] if trusted else copy['first_line']
    default = {'role_label': label, 'relationship': relation or label, 'speech_style': copy['speech_style'],
               'practice_backstory': copy['backstory'], 'opening_condition': texts.OPENING_CONDITION[difficulty],
               'scene': copy['scene'], 'first_action': '', 'first_line': neutral,
               'concerns': texts.DEFAULT_CONCERNS[:count]}
    core, user_side = _goal_core(data['user_goal'], label), ' '.join(story)

    def validate(output, final):
        concerns = list(dict.fromkeys(item for item in (_norm(item) for item in output['concerns']) if item))
        output = {key: _norm(value) for key, value in output.items() if key != 'concerns'}
        for key, value in [*output.items(), *(('concerns', item) for item in concerns)]:
            # 상대역 호출에 넘기기 전에 지시처럼 보이는 문구를 검사한다
            if looks_like_instruction(value) or _has(value, texts.INSULT_TERMS + FORBIDDEN):
                raise OutputInvalid(f'suspicious persona field {key}')
        if not output['first_line'] or not output['scene']:
            raise OutputInvalid('persona without opening')
        spoke_goal = _overlap(core, output['first_line']) >= 0.4  # 상대가 사용자의 할 말을 대신했다
        copied_story = bool(user_side) and _overlap(output['practice_backstory'], user_side) >= 0.6
        if not final and (spoke_goal or copied_story or len(concerns) < count):
            raise OutputInvalid('persona took the user side' if spoke_goal or copied_story else 'too few concerns')
        if spoke_goal:
            output['first_line'], output['first_action'] = neutral, ''
        if copied_story:
            output['practice_backstory'] = default['practice_backstory']
        concerns = (concerns + [item for item in texts.DEFAULT_CONCERNS if item not in concerns])[:count]
        if not trusted or not output['role_label'] or len(output['role_label']) > _cap(20):
            output['role_label'] = label  # 누구를 연기할지는 앱이 정한다
        output['first_action'] = _paren(output['first_action'])
        return {**output, 'concerns': concerns}
    return llm.run('persona', data, validate=validate, fallback=lambda: default)


def _dialogue(state, practice):
    return [{'turn_id': turn.get('id', ''), 'speaker': turn['speaker'], 'text': _m(state, turn['text'])}
            for turn in practice['turns']][-CONTEXT_TURNS:]


def _step(before, proposed):
    index, target = texts.EMOTIONS.index(before), texts.EMOTIONS.index(proposed)
    return texts.EMOTIONS[index + max(-1, min(1, target - index))]


def _active_practice(state):
    practice = state['practice']
    if not practice:
        raise FlowError(409, '먼저 연습 목표를 고르고 연습을 시작해 주세요.')
    if practice['ended']:
        raise FlowError(409, '이번 연습은 끝났어요. 피드백을 보거나 다시 연습해 주세요.')
    return practice


def practice_turn(state, message):
    practice = _active_practice(state)
    user_turns = [turn for turn in practice['turns'] if turn['speaker'] == 'user']
    if len(user_turns) >= MAX_PRACTICE:
        raise FlowError(409, '이번 연습의 대화 횟수를 모두 사용했어요. 피드백을 확인해 주세요.')
    context = [{'speaker': turn['speaker'], 'text': turn['text']} for turn in practice['turns'][-6:]]
    text, view = screen(state, message, 'practice', context)
    if text is None:
        return {'safety': view}
    turn_id = f'p{len(user_turns) + 1}'
    from_hint = _norm(text) in {_norm(hint) for hint in practice['hints']}
    practice['turns'].append({'speaker': 'user', 'id': turn_id, 'text': text, 'from_hint': from_hint})
    judged = _judge(state, practice, turn_id, text)
    concerns = practice.get('concerns', [])
    for concern in concerns:
        if concern['id'] in judged['addressed_concerns']:
            concern['addressed'] = True
    open_left = [concern for concern in concerns if not concern['addressed']]
    before = practice['emotion']
    proposed = 'listening' if open_left and judged['emotion'] == 'accepting' else judged['emotion']
    emotion = _step(before, proposed)  # 한 턴에 바로 옆 단계로만, 걸리는 점이 남으면 수긍까지 가지 않는다
    delivered = practice['delivered'] or judged['request_delivered']
    progress = max(practice['progress'], judged['progress'])
    count = len(user_turns) + 1
    ready = emotion == 'accepting' and delivered and not open_left and \
        count >= practice.get('min_turns', MIN_PRACTICE_TURNS[practice['difficulty']])
    if progress >= 3 and not ready:
        progress = 2  # 진척 3은 수긍, 구체적인 요청, 걸리는 점 해소, 최소 턴을 모두 채웠을 때만
    practice.update(emotion=emotion, progress=progress, delivered=delivered)
    practice['judgments'].append({'turn_id': turn_id, 'emotion_before': before, 'emotion': emotion,
                                  'progress': progress, 'tags': judged['tags'],
                                  'addressed': judged['addressed_concerns'], 'concerns_left': len(open_left)})
    ended = 'goal_reached' if progress == 3 else ('turn_limit' if count >= MAX_PRACTICE else None)
    reply = _partner(state, practice, text, judged['tags'], ended)
    practice['turns'].append({'speaker': 'partner', 'text': reply['line'], 'action': reply['action']})
    practice['ended'] = ended
    return {'reply': reply, 'emotion': emotion, 'emotion_label': texts.EMOTION_LABELS[emotion], 'turn_count': count,
            'max_turns': MAX_PRACTICE, 'ended': ended, 'ended_label': texts.END_REASONS.get(ended), 'safety': view}


def _judge(state, practice, turn_id, text):
    open_concerns = [{'id': concern['id'], 'text': _m(state, concern['text'])}
                     for concern in practice.get('concerns', []) if not concern['addressed']]
    open_ids = {concern['id'] for concern in open_concerns}
    data = {'goal': _m(state, practice['goal']), 'difficulty': practice['difficulty'],
            'opening_condition': practice['persona']['opening_condition'], 'current_emotion': practice['emotion'],
            'current_progress': practice['progress'], 'request_delivered_before': practice['delivered'],
            'open_concerns': open_concerns,
            'dialogue': _dialogue(state, practice)[:-1], 'user_turn': {'turn_id': turn_id, 'text': _m(state, text)}}

    def validate(output, final):
        output['addressed_concerns'] = [item for item in dict.fromkeys(output['addressed_concerns']) if item in open_ids]
        return output
    return llm.run('judge', data, validate=validate,
                   fallback=lambda: {'emotion': practice['emotion'], 'progress': practice['progress'],
                                     'request_delivered': False, 'tags': [], 'addressed_concerns': []})


def _partner(state, practice, text, tags, ended):
    persona = practice['persona']
    accept = practice['progress'] == 3
    open_concerns = [concern for concern in practice.get('concerns', []) if not concern['addressed']]
    data = {'persona': {key: persona[key] for key in ('role_label', 'relationship', 'speech_style', 'practice_backstory',
                                                      'opening_condition', 'scene')},
            'difficulty': practice['difficulty'], 'emotion': practice['emotion'],
            'emotion_label': texts.EMOTION_LABELS[practice['emotion']], 'accept_allowed': accept,
            'open_concern': _m(state, open_concerns[0]['text']) if open_concerns else '',
            'concerns_left': len(open_concerns),
            'closing': ended is not None, 'end_reason': ended or '', 'judge_tags': tags,
            'dialogue': _dialogue(state, practice)[:-1], 'user_turn': _m(state, text)}

    def validate(output, final):
        line, action = _norm(output['line']), _paren(output['action'])
        if not line or len(line) > _cap(300) or _sentences(line) > 4:
            raise OutputInvalid('partner line length')
        if _has(line + action, texts.INSULT_TERMS + texts.COACH_TERMS + FORBIDDEN):
            raise OutputInvalid('forbidden expression in partner line')
        if not accept and not ended and _SETTLED.search(line):
            raise OutputInvalid('partner settled before the app allowed it')  # 받아들일 조건 전에는 확정하지 않는다
        if 'asked_if_ai' in tags and texts.AI_ANSWER not in line:
            line, action = texts.AI_ANSWER, ''
        return {'line': line, 'action': action}

    def fallback():
        key = ('closing_goal' if accept else 'closing_limit') if ended else practice['emotion']
        return {'line': texts.AI_ANSWER if 'asked_if_ai' in tags else texts.PARTNER_FALLBACK[key], 'action': ''}
    return llm.run('partner', data, validate=validate, fallback=fallback)


def hint(state):
    """One sentence the user can try next. Persona and practice backstory are not sent (설계 9장)."""
    practice = _active_practice(state)
    _require_no_pending(state)
    if practice['progress'] == 0:
        focus = 'scene'
    elif practice['progress'] == 1:
        focus = 'i_statement'
    else:
        open_concerns = any(not concern['addressed'] for concern in practice.get('concerns', []))
        focus = 'listening' if open_concerns or practice['emotion'] == 'defensive' else 'request'
    lines = _card_lines(state['summary'])
    data = {'goal': _m(state, practice['goal']), 'partner_label': practice['persona']['role_label'], 'next_focus': focus,
            'user_summary': {key: [_m(state, line) for line in lines.get(key, [])]
                             for key in ('what_happened', 'how_i_felt', 'wants')},
            'dialogue': _dialogue(state, practice)[-8:]}

    def validate(output, final):
        text = _unquote(output['hint'])
        if not text or len(text) > _cap(120) or _sentences(text) > 2 or _has(text, FORBIDDEN) or looks_like_instruction(text):
            raise OutputInvalid('hint shape')
        return {'hint': text}
    text = llm.run('hint', data, validate=validate, fallback=lambda: {'hint': texts.HINT_FALLBACK[focus]})['hint']
    practice['hints'] = (practice['hints'] + [text])[-10:]  # 힌트는 사용자 발화로 기록하지 않는다
    return {'hint': text, 'safety': safety_view(state)}


# ---------------------------------------------------------------- stage 4: feedback
def feedback(state):
    practice = state['practice']
    user_turns = [turn for turn in practice['turns'] if turn['speaker'] == 'user'] if practice else []
    if not user_turns:
        raise FlowError(409, '먼저 대화를 연습해 주세요.')
    if practice['ended'] == 'safety_stop':
        raise FlowError(409, '안전 확인으로 멈춘 연습은 피드백 대신 다시 시작할 수 있어요.')
    _require_no_pending(state)
    if not practice['ended']:
        practice['ended'] = 'user_stop'
    status = 'achieved' if practice['ended'] == 'goal_reached' else 'not_yet'  # 달성 여부는 앱이 정한다
    turns = {turn['id']: _m(state, turn['text']) for turn in user_turns}
    hinted = {turn['id'] for turn in user_turns if turn.get('from_hint')}
    lines = _card_lines(state['summary'])
    data = {
        'goal': _m(state, practice['goal']), 'goal_status': status, 'end_reason': practice['ended'],
        'partner_label': practice['persona']['role_label'],
        'summary': {key: [_m(state, line) for line in lines.get(key, [])] for key in ('one_line', 'how_i_felt', 'wants')},
        'transcript': [{'turn_id': turn.get('id', ''), 'speaker': turn['speaker'], 'text': _m(state, turn['text']),
                        'from_hint': bool(turn.get('from_hint'))} for turn in practice['turns']],
        'judgments': practice['judgments'],
        'previous_rounds': [item for item in state['rounds'] if item['round'] != practice['round']][-3:],
    }
    output = llm.run('feedback', data, validate=partial(_validate_feedback, turns, hinted))
    if not practice['recorded']:
        practice['recorded'] = True
        state['rounds'] = (state['rounds'] + [{
            'round': practice['round'], 'goal': _m(state, practice['goal']), 'status': status,
            'end_reason': practice['ended'], 'user_turns': len(user_turns),
            'strength_quotes': [item['quote'] for item in output['strengths']]}])[-5:]
    return {'feedback': _feedback_view(output, status, practice), 'safety': safety_view(state)}


def _banned(text):
    return bool(text) and (_has(text, FORBIDDEN) or bool(_SCORE.search(text)) or bool(_PREDICTION.search(text)))


def _validate_feedback(turns, hinted, output, final):
    problems = []

    def quoted(item, allow_hint=True):
        quote = _unquote(item['quote'])
        turn_id = item['turn_id']
        if turn_id not in turns or len(quote) < 2 or _norm(quote) not in _norm(turns[turn_id]):
            return None  # 다온의 대사나 원문에 없는 문장을 인용하면 뺀다
        if not allow_hint and turn_id in hinted:
            return None
        return {**item, 'quote': quote}
    strengths = []
    for item in output['strengths']:
        kept = quoted(item, allow_hint=False)
        if kept and not _banned(kept['comment']):
            strengths.append(kept)
        else:
            problems.append('strength')
    improvements = []
    for item in output['improvements']:
        kept = quoted(item)
        if kept and kept['alternative'] and not _banned(kept['comment'] + kept['alternative']):
            improvements.append(kept)
        else:
            problems.append('improvement')
    turning = None
    if output['turning_point']['turn_id']:
        turning = quoted(output['turning_point'])
        if not turning or _banned(turning['comment']):
            turning = None
            problems.append('turning point')
    fields = {'goal_comment': output['goal_comment'], 'change': output['change'], 'coverage': output['coverage'],
              'next_step': output['next_step']['text']}
    for key, value in fields.items():
        if _banned(value):
            problems.append(key)
            fields[key] = ''
    if problems and not final:
        raise OutputInvalid('feedback problems: ' + ', '.join(problems))
    return {'goal_comment': fields['goal_comment'], 'strengths': strengths, 'improvements': improvements[:2],
            'turning_point': turning, 'change': fields['change'], 'coverage': fields['coverage'],
            'next_step': {'kind': output['next_step']['kind'], 'text': fields['next_step']}}


def _feedback_view(output, status, practice):
    achieved, copy = status == 'achieved', texts.FEEDBACK
    default_comment = copy['achieved_comment'] if achieved else copy['not_yet_comment']
    turning = output['turning_point']
    return {
        'goal': {'status': status, 'label': copy['achieved'] if achieved else copy['not_yet'],
                 'text': output['goal_comment'] or default_comment,
                 'goal_text': practice['goal']},
        'end_reason': practice['ended'], 'end_label': texts.END_REASONS[practice['ended']],
        'strengths': [{'turn_id': item['turn_id'], 'quote': item['quote'], 'criterion': texts.RUBRIC[item['criterion']],
                       'comment': item['comment']} for item in output['strengths']],
        'improvements': [{'turn_id': item['turn_id'], 'quote': item['quote'], 'criterion': texts.RUBRIC[item['criterion']],
                          'comment': item['comment'], 'alternative': item['alternative']} for item in output['improvements']],
        'turning_point': {'turn_id': turning['turn_id'], 'quote': turning['quote'], 'comment': turning['comment']}
        if turning else None,
        'change': output['change'],
        'next_step': output['next_step']['text'] or copy['next_step'],
        'coverage': output['coverage'],
    }


# ---------------------------------------------------------------- optional: pre-counseling note
def note(state, help_wanted=''):
    summary = state['summary']
    if not summary or not summary['confirmed']:
        raise FlowError(409, '상황 정리를 확인한 뒤 상담 전 준비 노트를 만들 수 있어요.')
    _require_no_pending(state)
    help_wanted = _norm(help_wanted)
    view = safety_view(state)
    if help_wanted:
        ok, view = screen_text(state, help_wanted, 'note')
        if not ok:
            return {'safety': view}
    lines = _card_lines(summary)
    data = {'confirmed_summary': {key: [_m(state, line) for line in value] for key, value in lines.items()},
            'user_notes': _m(state, state['extra_notes']), 'help_wanted_input': _m(state, help_wanted)}
    user_words = ' '.join([line for value in data['confirmed_summary'].values() for line in value]
                          + [data['user_notes'], data['help_wanted_input']])

    def validate(output, final):
        output = {key: _m(state, _norm(value)) for key, value in output.items()}
        for key, value in output.items():
            if _introduces(value, FORBIDDEN, user_words) or _NOTE_EXCLUDED.search(value) \
                    or looks_like_instruction(value):
                if not final:
                    raise OutputInvalid(f'note field {key} has excluded content')
                output[key] = ''  # 확인할 수 없거나 넣으면 안 되는 항목은 비워 둔다
        if not help_wanted:
            output['help_wanted'] = ''  # 사용자가 직접 밝혔을 때만 적는다
        return output

    def fallback():
        from backend.ai.demo import DemoModel
        return validate(DemoModel().generate(task='note', system='', data=data, schema={}), True)
    output = llm.run('note', data, validate=validate, fallback=fallback)
    sections = [{'key': key, 'title': texts.NOTE_TITLES[key], 'text': output[key]} for key in NOTE_SECTIONS]
    text = '\n\n'.join(f"[{section['title']}]\n{section['text']}" for section in sections)
    return {'note': {'sections': sections, 'text': text}, 'safety': view}


def translate_note(state, sections):
    """Korean version of a note the user wrote and checked in another language, for the Korean counselor.

    뜻을 옮기기만 한다. 사용자가 이미 확인한 글이므로 진단어 검사 대신 지시문·보안 표식만 막고,
    가림 표시는 한국어 표시로 바꾼다. 번역할 수 없으면 오류로 알린다(기본값 없음).
    """
    from backend.ai.privacy import to_korean_labels
    data = {'sections': [{'key': item['key'], 'text': _m(state, item['text'])} for item in sections]}
    source = {item['key']: item['text'] for item in data['sections']}

    def validate(output, final):
        result = {}
        for item in output['sections']:
            if item['key'] in source and item['key'] not in result:
                result[item['key']] = to_korean_labels(_norm(item['text']))
        if set(result) != set(source):
            raise OutputInvalid('translated sections do not match')
        for key, text in result.items():
            if bool(source[key].strip()) != bool(text) or looks_like_instruction(text):
                raise OutputInvalid(f'translation of {key} is empty or instruction-like')
        return {'sections': [{'key': key, 'text': result[key]} for key in source]}
    return llm.run('translate_report', data, validate=validate)
