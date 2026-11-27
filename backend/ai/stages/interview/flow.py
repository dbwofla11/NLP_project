"""Situation interview, answer extraction, and follow-up questions."""
from backend.ai import llm, texts
from backend.ai.schemas import OutputInvalid
from backend.ai.stages.common import (
    FORBIDDEN, FlowError, _cap, _introduces, _m, _norm, _unquote, looks_like_instruction,
)
from backend.ai.stages.safety.flow import _require_no_pending, safety_view, screen


# 처음 정해 둘 값(설계 4장·6장). 운영하면서 지표를 보고 조정한다.
MAX_INTERVIEW = 12
MIN_ANSWERS_FOR_SUMMARY = 3


def _order(turn_id):
    return int(turn_id[1:]) if turn_id[1:].isdigit() else 0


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
