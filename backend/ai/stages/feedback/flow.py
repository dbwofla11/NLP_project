"""Evidence-based feedback on a practice conversation."""
import re
from functools import partial

from backend.ai import llm, texts
from backend.ai.schemas import OutputInvalid
from backend.ai.stages.common import FORBIDDEN, FlowError, _has, _m, _norm, _unquote
from backend.ai.stages.safety.flow import _require_no_pending, safety_view
from backend.ai.stages.summary.flow import _card_lines


_SCORE = re.compile(r'\d+\s*점(수|이|을|으로|짜리|\s|$|[.,!?])|점수|\b\d+\s*(/\s*\d+|out\s+of\s+\d+|points?)\b|\bscore',
                    re.IGNORECASE)
_PREDICTION = re.compile(r'실제(로)?\s*(상대|그분|팀장님?)?\s*(도|에서도)?\s*(같은|똑같은|이렇게)\s*반응'
                         r'|\b(they|he|she|the\s+other\s+person)\s+(will|would)\s+(also\s+)?(react|respond)\s+the\s+same\b'
                         r'|\bin\s+real\s+life,?\s+(they|he|she)\s+will\b', re.IGNORECASE)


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
