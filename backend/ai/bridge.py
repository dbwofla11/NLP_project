"""Connect the v1 conversation workflow (backend/workflow.py) to the Daon AI pipeline (flow.py).

v1 화면은 대화를 회원별 DB 문서로 저장한다. 파이프라인 상태(9가지 항목, 확인 질문, 위기 잠금, 상대 설정,
감정 상태·진척, 회차 기록)는 서명 토큰 대신 그 문서의 `ai` 칸에 둔다. 이 모듈은
  - 워크플로 단계(task)를 파이프라인 단계로 옮겨 실행하고,
  - 결과를 v1 화면 형식(요약 4칸, 피드백 4항목, 상담 전 리포트)으로 바꾸며,
  - 화면에 보낼 값(public)에서 연습용 속사정·턴 판단·추출 근거 같은 내부 값을 뺀다.
키가 없으면 같은 흐름을 규칙 기반 예시 모델이 처리한다(config.ai_mode()).
"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone

from fastapi import HTTPException

from backend.ai import config, flow, llm, safety, session as ai_session, texts
from backend.ai.privacy import clean_terms

SUMMARY_FIELDS = ('event', 'feelings', 'unknowns', 'wishes')
DIFFICULTIES = ('easy', 'normal', 'hard')
PARTNERS = ('original', 'trusted')
NOT_GENERATED = '다온이 지금 답을 만들지 못했어요. 저장된 내용은 유지했어요. 잠시 후 다시 시도해 주세요.'
# 화면은 질문에 답한 수가 3개가 되어야 '정리하기'를 연다. 인터뷰는 고민 글까지 답으로 세므로 4개 전에는 정리를 제안하지 않는다.
V1_MIN_ANSWERS = 4
# 인터뷰어의 행동 -> 화면 메시지 종류. 되물어서 풀어 준 말은 풀어 준 원래 말의 종류를 따른다.
MESSAGE_KINDS = {'ask': 'question', 'more': 'question', 'acknowledge': 'question',
                 'offer_summary': 'summary_offer', 'to_summary': 'summary_offer'}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _fail(status, code, message):
    raise HTTPException(status, {'code': code, 'message': message})


def mode():
    """'ai' when an OpenAI key is configured, otherwise the rule-based 'demo' model."""
    return config.ai_mode()


def public_config():
    current = mode()
    return {'aiMode': current, 'consentRequired': current == 'ai', 'relay': config.relay_host() if current == 'ai' else ''}


# ---------------------------------------------------------------- state, consent, lock
def new_state(redact_terms=(), consent=None):
    state = ai_session.new_state(mode(), clean_terms(redact_terms), flow.MAX_INTERVIEW)
    for key in ('v', 'ts'):  # 서명 토큰에서만 쓰는 값
        state.pop(key, None)
    state.update(consent=consent, links={}, candidate=None, summaryRevision=None, lastHint=None, pendingSupport=None)
    state['interview']['min_answers'] = V1_MIN_ANSWERS
    return state


def ensure(s):
    """Sessions saved before the AI connection have no AI state; start one when it is first needed."""
    if not isinstance(s.get('ai'), dict):
        s['ai'] = new_state()
    s['ai']['interview'].setdefault('min_answers', V1_MIN_ANSWERS)
    return s['ai']


def _consent(data):
    consent = data.get('consent')
    if not isinstance(consent, dict) or consent.get('transfer') is not True or consent.get('sensitive') is not True:
        _fail(422, 'CONSENT_REQUIRED', '시작하려면 두 가지 안내를 확인하고 동의해 주세요.')
    return {'transfer': True, 'sensitive': True, 'relay': config.relay_host(), 'at': _now()}


def _redact_terms(data):
    terms = data.get('redactTerms', [])
    if not isinstance(terms, list) or len(terms) > 10 or any(not isinstance(term, str) for term in terms):
        _fail(422, 'INVALID_REDACT_TERMS', '가릴 이름을 확인해 주세요.')
    return clean_terms(terms)


def start(data):
    """AI state for a new conversation. In AI mode nothing is sent before both consents (설계 10장)."""
    consent = _consent(data) if mode() == 'ai' else None
    return new_state(_redact_terms(data), consent)


def consent_required(s):
    return mode() == 'ai' and not (ensure(s).get('consent') or {}).get('sensitive')


def give_consent(s, data):
    """Consent for a conversation that started in demo mode before the AI key was configured."""
    if mode() != 'ai':
        _fail(409, 'CONSENT_NOT_NEEDED', '지금은 예시 모드라 동의가 필요하지 않아요.')
    state = ensure(s)
    state['consent'] = _consent(data)
    state['redact'] = clean_terms(list(state['redact']) + _redact_terms(data))


def locked(s):
    return bool(ensure(s)['safety']['locked'])


def support_message(s, data):
    state = ensure(s)
    if not state['safety']['locked']:
        _fail(409, 'SUPPORT_NOT_NEEDED', '지금은 지원 대화가 필요하지 않아요.')
    content = data.get('content')
    if not isinstance(content, str) or not content.strip():
        _fail(422, 'INVALID_INPUT', '하고 싶은 말을 적어 주세요.')
    if len(content) > 1000:
        _fail(422, 'INVALID_INPUT', '1,000자 안쪽으로 적어 주세요.')
    state['pendingSupport'] = content


def resume(s):
    """Unlock only when the latest support message passed the re-check (설계 3장). No model call."""
    try:
        flow.resume(ensure(s))
    except flow.FlowError as exc:
        _fail(409, 'RESUME_BLOCKED', exc.message)


# ---------------------------------------------------------------- summary conversions
def _card_lines(card):
    return [f"{section['label']}: {line}" if section['label'] else line
            for section in card['sections'] for line in section['lines']]


def summary_fields(cards):
    """AI summary cards -> the four editable v1 fields."""
    lines = {card['key']: _card_lines(card) for card in cards}
    unknowns = lines.get('unknowns', []) + [texts.OTHER_VIEW_PREFIX + line for line in lines.get('other_view', [])]
    return {'event': '\n'.join(lines.get('what_happened') or lines.get('one_line', [])),
            'feelings': '\n'.join(lines.get('how_i_felt', [])),
            'unknowns': '\n'.join(unknowns),
            'wishes': '\n'.join(lines.get('wants', []))}


def _confirmed(fields, candidate):
    """The user's confirmed v1 summary as AI cards. User edits win over the earlier AI candidate."""
    def lines(text):
        return [line.strip() for line in str(text or '').splitlines() if line.strip()][:8]

    def card(key, title, items):
        return {'key': key, 'title': title, 'rejectable': key != 'one_line', 'edited': True,
                'sections': [{'label': '', 'lines': items}]}
    # 요약이 만들어진 뒤 화면 언어를 바꿨을 수 있으니 두 언어의 '상대 입장' 머리말을 모두 알아본다
    prefixes = [texts.table(language)['OTHER_VIEW_PREFIX'].strip() for language in texts.LANGUAGES]
    unknowns, other_view = [], []
    for line in lines(fields.get('unknowns')):
        prefix = next((item for item in prefixes if line.startswith(item)), None)
        if prefix:
            other_view.append(line.removeprefix(prefix).strip())
        else:
            unknowns.append(line)
    titles = texts.CARD_TITLES
    cards = [card('one_line', titles['one_line'], []), card('what_happened', titles['what_happened'], lines(fields.get('event'))),
             card('how_i_felt', titles['how_i_felt'], lines(fields.get('feelings'))),
             card('unknowns', titles['unknowns'], unknowns), card('wants', titles['wants'], lines(fields.get('wishes')))]
    if other_view:
        cards.append(card('other_view', titles['other_view'], other_view))
    return {'cards': cards, 'partner_label': (candidate or {}).get('partnerLabel') or texts.PARTNER_LABEL, 'confirmed': True}


def summary_edits(s):
    """Text the user wrote into the saved summary (not copied from the AI candidate); it is screened first."""
    candidate, summary = s.get('summaryCandidate') or {}, s.get('summary') or {}
    return '\n'.join(summary[key] for key in SUMMARY_FIELDS
                     if str(summary.get(key) or '').strip() and summary.get(key) != candidate.get(key))


# ---------------------------------------------------------------- practice readiness
def _snapshot_revision(s):
    return ((s.get('practice') or {}).get('summarySnapshot') or {}).get('revision')


def needs_goals(s):
    state = ensure(s)
    return not state['goals_offered'] or state['summaryRevision'] != _snapshot_revision(s)


def _active_practice(s, state):
    practice = state['practice']
    current = state['summaryRevision'] is not None and state['summaryRevision'] == _snapshot_revision(s)
    return practice if practice and current and practice.get('summaryRevision') == state['summaryRevision'] else None


def practice_problem(s):
    """(code, message) when a practice message or hint cannot be accepted yet."""
    practice = _active_practice(s, ensure(s))
    if not practice:
        return 'PRACTICE_NOT_READY', '연습 목표를 먼저 골라 주세요.'
    if practice['ended']:
        return 'PRACTICE_ENDED', '이번 연습은 끝났어요. 연습을 마치거나 다시 연습해 주세요.'
    return None


def setup_choice(s, data):
    goal, difficulty, partner = data.get('goal'), data.get('difficulty', 'normal'), data.get('partner', 'original')
    if not isinstance(goal, str) or not goal.strip() or len(goal.strip()) > 200:
        _fail(422, 'INVALID_GOAL', '연습 목표를 200자 안쪽으로 골라 주세요.')
    if difficulty not in DIFFICULTIES or partner not in PARTNERS:
        _fail(422, 'INVALID_PRACTICE_OPTION', '난이도와 연습 상대를 확인해 주세요.')
    if partner == 'original' and ensure(s)['safety']['abuse']:  # 폭력·학대 신호 뒤에는 가해 상대를 연기하지 않는다
        _fail(409, 'ALTERNATIVE_ONLY', '이 상황에서는 원래 상대 대신 믿을 만한 사람에게 털어놓는 연습을 할 수 있어요.')
    return {'goal': goal.strip(), 'difficulty': difficulty, 'partner': partner}


def _user_turns(practice):
    return sum(turn['speaker'] == 'user' for turn in practice['turns'])


# ---------------------------------------------------------------- tasks
@contextmanager
def _interviewing(state):
    """flow.py closes the interview once a summary exists, but v1 lets people keep talking after it.
    The summary that the practice uses is set aside while the interview or a new candidate runs."""
    kept = state['summary']
    state['summary'] = None
    try:
        yield
    finally:
        state['summary'] = kept


def _absorb(s, state):
    """Run the interview on every saved user text the AI has not seen yet (normally just the latest one).
    Returns the last interview result, or None when there was nothing new."""
    links = state['links']
    items = [] if 'concern' in links else [('concern', s['initialConcern'])]
    items += [(m['id'], m['content']) for m in s['clarification']['messages'] if m['role'] == 'user' and m['id'] not in links]
    result = None
    for index, (key, text) in enumerate(items):
        interview = state['interview']
        if interview['exchanges'] >= interview['limit']:
            interview['limit'] = interview['exchanges'] + 1  # v1은 계속 이야기할 수 있다. 다온은 정리를 다시 권한다
        result = flow.interview_step(state, 'answer', text)
        links[key] = True
        if state['safety']['locked'] or state['safety']['pending']:
            for later, _ in items[index + 1:]:  # 확인 질문의 답으로 잘못 읽히지 않게 이전 기록은 건너뛴다
                links[later] = 'skipped'
            break
    return result


def _held(result):
    """The screening held the input: a meaning-check question to show, or None when the crisis screen opened."""
    check = result['safety'].get('check')
    return {'content': check, 'kind': 'safety_check'} if check else None


def _question(s, state):
    with _interviewing(state):
        result = _absorb(s, state) or flow.next_question(state)
    if 'interview' in result:
        view = result['interview']
        action = view.get('explains') if view['action'] == 'explain' else view['action']
        # 다온의 말을 되물은 답(meta)은 상황 답변으로 세지 않는다
        return {'message': {'content': view['message'], 'kind': MESSAGE_KINDS.get(action, 'question')},
                'uncounted': bool(view.get('meta'))}
    return {'message': _held(result)}


def _summary(s, state):
    with _interviewing(state):
        absorbed = _absorb(s, state)  # 질문 생성이 실패해 남은 답도 먼저 안전 분류와 추출을 거친다
        if absorbed and 'interview' not in absorbed:
            return {'summary': None, 'message': _held(absorbed)}  # 확인 질문이나 위기 화면이 먼저다
        result = flow.make_summary(state)['summary']
    state['candidate'] = {'partnerLabel': result['partner_label']}
    return {'summary': summary_fields(result['cards'])}


def _goals(s, state):
    snapshot = s['practice']['summarySnapshot']
    state['summary'] = _confirmed(snapshot, state['candidate'])
    state['extra_notes'] = ''
    flow.offer_goals(state)
    state['summaryRevision'] = snapshot['revision']
    return {}


def _setup(s, state):
    choice = s['practice']['setup']
    result = flow.start_practice(state, choice['goal'], choice['difficulty'], choice['partner'])
    if 'practice' not in result:
        return {'opening': None}  # 직접 쓴 목표에서 위기 신호가 나오면 위기 화면으로
    state['practice']['summaryRevision'] = state['summaryRevision']
    state['lastHint'] = None
    first = state['practice']['turns'][0]
    return {'opening': {'content': first['text'], 'action': first['action']}}


def _reply(s, state):
    message = next(m for m in reversed(s['practice']['messages']) if m['role'] == 'user')
    result = flow.practice_turn(state, message['content'])
    if 'reply' in result:
        return {'reply': {'content': result['reply']['line'], 'action': result['reply']['action'], 'kind': 'partner'}}
    return {'reply': _held(result)}


def _hint(s, state):
    text = flow.hint(state)['hint']
    state['lastHint'] = {'text': text, 'turns': _user_turns(state['practice'])}
    return {}


def _quote(item):
    return f"“{item['quote']}”\n{item['criterion']} · {item['comment']}"


def feedback_fields(view):
    """AI feedback -> the four coach bubbles (내 표현, 상대 반응, 다른 관점, 다음 대화)."""
    goal, turning, copy = view['goal'], view['turning_point'], texts.FEEDBACK_FIELDS
    response = [copy['goal'].format(goal=goal['goal_text']),
                copy['result'].format(label=goal['label'], end=view['end_label']) + f"\n{goal['text']}"]
    if turning:
        response.append(copy['turning'].format(quote=turning['quote']) + f"\n{turning['comment']}")
    perspective = [_quote(item) for item in view['improvements']] or [copy['no_improvement']]
    perspective += [copy['change'].format(text=view['change'])] if view['change'] else []
    perspective += [view['coverage']] if view['coverage'] else []
    alternatives = [f"“{item['alternative']}”" for item in view['improvements'] if item['alternative']]
    next_options = ([copy['alternatives'], *alternatives] if alternatives else []) + [view['next_step']]
    return {'expression': '\n\n'.join([_quote(item) for item in view['strengths']] or [copy['no_strength']]),
            'response': '\n\n'.join(response), 'perspective': '\n\n'.join(perspective),
            'nextOptions': '\n\n'.join(next_options)}


def _feedback(s, state):
    return {'feedback': feedback_fields(flow.feedback(state)['feedback'])}


def _support(s, state):
    message = state['pendingSupport'] or ''
    flow.support(state, message)
    state['pendingSupport'] = None
    return {}


def _check_summary(s, state):
    text = summary_edits(s)
    if text:
        flow.screen_text(state, text, 'summary')
    return {}


def _check_reflection(s, state):
    text = s['reflection']['thought']
    if text.strip():
        flow.screen_text(state, text, 'reflection')
    return {}


TASKS = {'question': _question, 'summary': _summary, 'goals': _goals, 'setup': _setup, 'reply': _reply,
         'hint': _hint, 'feedback': _feedback, 'support': _support, 'check_summary': _check_summary,
         'check_reflection': _check_reflection}


@contextmanager
def _errors():
    """Pipeline exceptions -> v1 error bodies. A failure is never turned into a demo success."""
    try:
        yield
    except flow.FlowError as exc:
        code = str(exc.extra.get('code') or 'AI_STEP_NOT_READY').upper()
        raise HTTPException(exc.status, {'code': code, 'message': exc.message}) from exc
    except safety.SafetyUnavailable as exc:
        raise HTTPException(503, {'code': 'SAFETY_UNAVAILABLE',
                                  'message': safety.unavailable_message(config.region())}) from exc
    except llm.StageFailed as exc:
        raise HTTPException(502, {'code': 'AI_GENERATION_FAILED', 'message': NOT_GENERATED}) from exc


def generate(task, s):
    """Run one workflow task in the conversation's screen language (s['language']).
    Returns the task result plus the updated AI state to store."""
    state = ensure(s)
    llm.bind_session(state['sid'])
    with texts.use(s.get('language')), _errors():
        result = TASKS[task](s, state)
    return {**result, 'ai': state, 'mode': mode()}


def report(context, s):
    """Pre-counseling report from the summary and additions the user approved (설계 '상담 전 준비 노트')."""
    state = deepcopy(ensure(s))  # 리포트는 대화 기록을 바꾸지 않는다
    llm.bind_session(state['sid'])
    approved, extras = context['approved_summary'], context['approved_additions']
    confirmed = s.get('summary') or {}
    written = [approved[key] for key in SUMMARY_FIELDS if approved[key].strip() and approved[key] != confirmed.get(key)]
    written += [f"{item['heading']}\n{item['text']}" for item in extras]
    with texts.use(s.get('language')), _errors():  # 초안은 사용자의 언어로 만든다(상담사용 한국어본은 translate_report)
        if written:
            ok, view = flow.screen_text(state, '\n'.join(written), 'note')
            if not ok:
                raise HTTPException(423, {'code': 'SAFETY_LOCKED', 'message': view['crisis']['message'],
                                          'crisis': _crisis(view['crisis'])})
        state['summary'] = _confirmed(approved, state['candidate'])
        state['extra_notes'] = ''
        sections = flow.note(state, '')['note']['sections']
    note = {section['key']: section['text'] for section in sections}

    def items(key):
        return [note[key]] if note[key].strip() else []
    return {'focus': note['talk_about'] or None, 'events': items('what_happened'),
            'thoughts': items('thoughts_feelings_actions'), 'emotions': [], 'behaviors': [],
            'unknowns': items('unknowns'), 'desired_support': items('help_wanted'), 'additions': extras,
            'mode': mode()}


def translate_report(sections, s):
    """Korean version of the pre-counseling note the user wrote and checked in their own language.

    외국인 학생은 자기 언어로 초안을 고치고, 상담사에게는 한국어본을 보낸다. 고친 글은 먼저 안전 분류를 거친다.
    """
    state = deepcopy(ensure(s))
    llm.bind_session(state['sid'])
    with texts.use(s.get('language')), _errors():
        written = '\n'.join(item['text'] for item in sections if item['text'].strip())
        if written:
            ok, view = flow.screen_text(state, written, 'note')
            if not ok:
                raise HTTPException(423, {'code': 'SAFETY_LOCKED', 'message': view['crisis']['message'],
                                          'crisis': _crisis(view['crisis'])})
        result = flow.translate_note(state, sections)
    return {'sections': result['sections'], 'mode': mode()}


# ---------------------------------------------------------------- what the screen may see
def _crisis(payload):
    if not payload:
        return None
    return {'level': payload['level'], 'title': payload['title'], 'message': payload['message'],
            'contacts': payload['contacts'], 'otherRegion': payload['other_region'],
            'supportGuide': payload['support_guide'], 'canResume': payload['can_resume']}


def _practice_view(state, practice):
    persona, turns = practice['persona'], _user_turns(practice)
    hint = state['lastHint'] if state['lastHint'] and state['lastHint']['turns'] == turns else None
    return {'round': practice['round'], 'roleLabel': persona['role_label'],
            'badge': texts.PRACTICE_BADGE.format(role=persona['role_label']), 'scene': persona['scene'],
            'goal': practice['goal'], 'difficulty': practice['difficulty'],
            'difficultyLabel': texts.DIFFICULTY_LABELS[practice['difficulty']], 'partner': practice['partner'],
            'emotion': practice['emotion'], 'emotionLabel': texts.EMOTION_LABELS[practice['emotion']],
            'turnCount': turns, 'maxTurns': flow.MAX_PRACTICE, 'ended': practice['ended'],
            'endedLabel': texts.END_REASONS.get(practice['ended']), 'hint': hint['text'] if hint else None}


def public(s, language='ko'):
    """AI fields for the screen in the screen language. Persona backstory, judge results and slot evidence
    stay on the server."""
    with texts.use(language):
        return _public(s)


def _public(s):
    state = s['ai'] if isinstance(s.get('ai'), dict) else new_state()
    current = mode()
    view = flow.safety_view(state)
    ready = state['summaryRevision'] is not None and state['summaryRevision'] == _snapshot_revision(s)
    practice = _active_practice(s, state)
    return {
        'mode': current,
        'consent': {'required': current == 'ai' and not (state.get('consent') or {}).get('sensitive'),
                    'relay': config.relay_host() if current == 'ai' else ''},
        'safety': {'care': view['care'], 'careNotice': view['care_notice'], 'crisis': _crisis(view['crisis']),
                   'checkPending': bool(state['safety']['pending'])},
        'support': [{'speaker': item['speaker'], 'text': item['text']} for item in state['support']]
        if state['safety']['locked'] else [],
        'setup': {'goals': state['goals_offered'], 'alternativeOnly': state['safety']['abuse'],
                  'alternativeGoals': texts.ALTERNATIVE_GOALS,
                  'partnerLabel': (state['summary'] or {}).get('partner_label') or texts.PARTNER_LABEL}
        if ready else None,
        'practice': _practice_view(state, practice) if practice else None,
    }
