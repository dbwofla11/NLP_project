"""Practice persona, simulated dialogue, and hints."""
import re

from backend.ai import llm, texts
from backend.ai.schemas import OutputInvalid
from backend.ai.stages.common import (
    FORBIDDEN, FlowError, _bigrams, _cap, _has, _m, _norm, _unquote, looks_like_instruction,
)
from backend.ai.stages.safety.flow import _require_no_pending, safety_view, screen, screen_text
from backend.ai.stages.summary.flow import _card_lines


MAX_PRACTICE = 20
CONTEXT_TURNS = 12
# 연습의 호흡(2026-11-24 조정). 상대는 걸리는 점을 모두 풀고 최소 턴을 채운 뒤에만 요청을 받아들인다.
CONCERN_COUNT = {'easy': 1, 'normal': 2, 'hard': 3}
MIN_PRACTICE_TURNS = {'easy': 2, 'normal': 4, 'hard': 6}

# 받아들일 조건이 되기 전에 요청을 확정하는 상대 대사("알겠습니다. 그럼 그걸로 하죠", "Okay, let's go with that")
_SETTLED = re.compile(r'(그렇게|그걸로|그것으로|그대로)\s*(하죠|해요|할게요|합시다|하겠습니다|진행)'
                      r'|(으로|로)\s*(하죠|보죠|합시다|진행하죠|정하죠|정할게요)|(알겠어요|알겠습니다)[.,!]?\s*그럼'
                      r"|\blet'?s\s+go\s+with\b|\b(ok(ay)?|alright|sure|fine)[,.!]?\s+(then\s+)?let'?s\s+do\b"
                      r"|\b(i|we)\s+can\s+do\s+that\b|\bthat\s+works\s+for\s+me\b|\bit'?s\s+a\s+deal\b"
                      r"|\b(ok(ay)?|alright|fine)[,.!]?\s+(then\s+)?(we'?ll|i'?ll)\s+(do|go\s+with|make)\b", re.IGNORECASE)
_GOAL_VERB = re.compile(r'\s*(말하기|말씀드리기|부탁하기|부탁드리기|전하기|요청하기|여쭤보기|물어보기|묻기|꺼내기|하기)$')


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
