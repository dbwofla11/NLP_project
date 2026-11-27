"""Situation summary, user confirmation, and practice goals."""
from functools import partial

from backend.ai import llm, texts
from backend.ai.schemas import OutputInvalid
from backend.ai.stages.common import (
    FORBIDDEN, FlowError, _bigrams, _cap, _introduces, _m, _norm, _unquote, looks_like_instruction,
)
from backend.ai.stages.interview.flow import _answers, _interview_view, _interviewer
from backend.ai.stages.safety.flow import _require_no_pending, safety_view, screen_text


CARD_SLOTS = {'what_happened': ['event'], 'how_i_felt': ['emotion', 'thought', 'action'], 'wants': ['want']}


def _card_lines(summary):
    """Confirmed summary as {card key: [lines]}, with sub-section labels kept as prefixes."""
    result = {}
    for card in summary['cards']:
        result[card['key']] = [f"{section['label']}: {line}" if section['label'] else line
                               for section in card['sections'] for line in section['lines']]
    return result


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
