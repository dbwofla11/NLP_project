"""Authenticated, persistent six-step conversation workflow."""
import hashlib
import hmac
import json
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend import counseling, i18n
from backend.ai import bridge, texts
from backend.ai.privacy import omit_contacts

try:
    from .workflow_store import Store, load_session, save_session
except ImportError:
    from workflow_store import Store, load_session, save_session

STEPS = ('clarification', 'summary', 'practice', 'reflection', 'feedback')
SUMMARY_FIELDS = ('event', 'feelings', 'unknowns', 'wishes')
FEEDBACK_FIELDS = ('expression', 'response', 'perspective', 'nextOptions')
COOKIE = 'daon_auth_v1'


def now():
    return datetime.now(timezone.utc).isoformat()


def fail(status, code, message):
    raise HTTPException(status, {'code': code, 'message': message})


def text(data, key, required=True):
    value = data.get(key)
    if not isinstance(value, str) or (required and not value.strip()):
        fail(422, 'INVALID_INPUT', '입력 내용을 확인해 주세요.')
    return value  # Preserve original content, including line breaks and spaces.


def email(data):
    value = text(data, 'email').strip().lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value):
        fail(422, 'INVALID_EMAIL', '이메일 형식을 확인해 주세요.')
    return value


def password(data, key='password'):
    value = text(data, key)
    if len(value) < int(os.environ.get('DAON_PASSWORD_MIN_LENGTH', '8')):
        fail(422, 'INVALID_PASSWORD', '비밀번호 길이를 확인해 주세요.')
    return value


def password_hash(value, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', value.encode(), salt.encode(), 600_000).hex()
    return salt + ':' + digest


def password_matches(value, stored):
    return hmac.compare_digest(password_hash(value, stored.split(':')[0]), stored)


DUMMY_PASSWORD_HASH = password_hash('unused-account-password', '0'*32)


def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def profile(row):
    # app_language: 계정에 저장한 앱 언어(ko·en). 열을 추가하는 DB 준비 전의 행도 한국어로 읽는다.
    language = row['app_language'] if 'app_language' in row.keys() else 'ko'
    return {**{key: row[key] for key in ('id', 'name', 'email')}, 'appLanguage': texts.normalize(language)}


async def body(request):
    if request.headers.get('x-daon-request') != '1':
        fail(403, 'INVALID_REQUEST_ORIGIN', '요청을 확인해 주세요.')
    origin = request.headers.get('origin')
    if origin and origin.rstrip('/') != str(request.base_url).rstrip('/'):
        fail(403, 'INVALID_REQUEST_ORIGIN', '같은 서비스에서 요청해 주세요.')
    if request.headers.get('content-type', '').split(';')[0] != 'application/json':
        fail(400, 'JSON_REQUIRED', 'JSON 요청이 필요해요.')
    chunks, length = [], 0
    async for chunk in request.stream():
        length += len(chunk)
        if length > int(os.environ.get('DAON_MAX_BODY_BYTES', str(2 * 1024 * 1024))):
            fail(413, 'REQUEST_TOO_LARGE', '서버가 처리할 수 있는 요청 크기를 초과했어요. 내용은 잘라 저장하지 않았어요.')
        chunks.append(chunk)
    try:
        value = json.loads(b''.join(chunks))
    except (ValueError, UnicodeDecodeError):
        fail(400, 'INVALID_JSON', '요청 형식을 확인해 주세요.')
    if not isinstance(value, dict):
        fail(400, 'INVALID_JSON', '요청 형식을 확인해 주세요.')
    return value


def generate(task, session):
    """AI boundary: every workflow task runs through the Daon AI pipeline (backend/ai/bridge.py).

    키가 있으면 OpenAI(또는 호환 게이트웨이), 없으면 같은 흐름을 규칙 기반 예시 모델이 처리한다.
    실패는 예시 응답으로 바꾸지 않고 오류로 돌려주며, 저장한 답변과 발화는 그대로 둔다.
    """
    return bridge.generate(task, session)


def report_context(data):
    """Approved report input. Run inside texts.use(language): removed contacts are marked in that language."""
    summary = data.get('approved_summary')
    additions = data.get('approved_additions')
    if not isinstance(summary, dict) or set(summary) != set(SUMMARY_FIELDS) or not isinstance(additions, list):
        fail(422, 'INVALID_REPORT', '포함할 요약과 추가 항목을 확인해 주세요.')

    def clean(value):
        if not isinstance(value, str):
            fail(422, 'INVALID_REPORT', '리포트 내용은 글로 입력해 주세요.')
        return omit_contacts(value).strip()

    approved = {k: clean(v) for k, v in summary.items()}
    extras = []
    for item in additions:
        if not isinstance(item, dict) or set(item) != {'heading', 'text'}:
            fail(422, 'INVALID_REPORT', '추가할 항목을 확인해 주세요.')
        heading, content = clean(item['heading']), clean(item['text'])
        if not heading or not content:
            fail(422, 'INVALID_REPORT', '추가 항목의 제목과 내용을 입력해 주세요.')
        extras.append({'heading': heading, 'text': content})
    if not any(approved.values()) and not extras:
        fail(422, 'EMPTY_REPORT', '리포트에 포함할 내용을 하나 이상 입력해 주세요.')
    return {'approved_summary': approved, 'approved_additions': extras}


def generate_report(context, session):
    """Counselor report draft from the approved summary and additions only (AI 파이프라인의 준비 노트).
    The draft is in the screen language (session['language'])."""
    return bridge.report(context, session)


REPORT_SECTION_KEY = re.compile(r'[a-z][a-z0-9_]{0,39}')


def translation_sections(data):
    """Sections of a checked report draft to put into Korean. Run inside texts.use(language)."""
    sections = data.get('sections')
    if not isinstance(sections, list) or not 1 <= len(sections) <= 12:
        fail(422, 'INVALID_REPORT', '번역할 리포트 내용을 확인해 주세요.')
    result, seen = [], set()
    for item in sections:
        if not isinstance(item, dict) or set(item) != {'key', 'text'} or not isinstance(item['key'], str) \
                or not REPORT_SECTION_KEY.fullmatch(item['key']) or item['key'] in seen or not isinstance(item['text'], str):
            fail(422, 'INVALID_REPORT', '번역할 리포트 내용을 확인해 주세요.')
        if len(item['text']) > 4000:
            fail(422, 'INVALID_REPORT', '항목마다 4,000자 안쪽으로 적어 주세요.')
        seen.add(item['key'])
        result.append({'key': item['key'], 'text': omit_contacts(item['text']).strip()})
    if not any(item['text'] for item in result):
        fail(422, 'EMPTY_REPORT', '리포트에 포함할 내용을 하나 이상 입력해 주세요.')
    return result


def translate_report(sections, session):
    """Korean version of the report draft the user checked in their own language (for the counselor)."""
    return bridge.translate_report(sections, session)


def new_message(role, content, **extra):
    return {'id': uuid.uuid4().hex, 'role': role, 'content': content, 'createdAt': now(), **extra}


def document(concern, ai_state, language='ko'):
    stamp = now()
    return {'schemaVersion': 1, 'sessionId': uuid.uuid4().hex, 'title': concern.strip().splitlines()[0], 'createdAt': stamp, 'updatedAt': stamp, 'version': 1, 'status': 'in_progress', 'currentStep': 'clarification', 'completedSteps': [], 'initialConcern': concern,
            # Screen language of the latest request ('ko' or 'en'). New AI text follows it; saved text stays as written.
            'language': language,
            'drafts': {}, 'clarification': {'messages': [], 'answeredQuestionCount': 0}, 'summary': None, 'summaryCandidate': None, 'summaryHistory': [], 'summaryDirty': False,
            'practice': {'started': False, 'finished': False, 'summarySnapshot': None, 'setup': None, 'messages': [], 'utteranceEvaluations': [], 'history': []}, 'reflection': {'thought': ''}, 'feedback': None, 'pendingOperation': None, 'lastError': None,
            # AI pipeline state (backend/ai/bridge.py). Responses expose only bridge.public().
            'ai': ai_state}


def present(s, language='ko'):
    """A session as the screen sees it in the screen language: internal AI state replaced by its public view."""
    return {**s, 'ai': bridge.public(s, language), 'lastError': i18n.localize_error(s.get('lastError'), language)}


def allowed_step(s, step):
    if step not in STEPS:
        fail(422, 'INVALID_STEP', '진행 단계를 확인해 주세요.')
    allowed = {'clarification': True, 'summary': s['summaryCandidate'] is not None or s['summary'] is not None,
               'practice': s['practice']['started'], 'reflection': s['practice']['finished'], 'feedback': s['feedback'] is not None}
    if not allowed[step]:
        fail(409, 'STEP_NOT_READY', '이전 단계를 먼저 완료해 주세요.')


# Steps that wait while the crisis screen is open (AI 설계 3장).
AI_ACTIONS = {'clarification/questions', 'clarification/answers', 'summary/generations', 'summary', 'practice/start',
              'practice/setup', 'practice/messages', 'practice/replies', 'practice/hints', 'reflection',
              'feedback/generations', 'complete'}
# Requests whose words reach the model. In AI mode they need both consents first (AI 설계 10장).
CONSENT_ACTIONS = (AI_ACTIONS - {'complete'}) | {'support/messages'}


def mutate(s, action, data):
    """Validate and apply user state. Return an optional AI task (backend/ai/bridge.py TASKS)."""
    step = s['currentStep']
    if action in AI_ACTIONS and bridge.locked(s):
        fail(423, 'SAFETY_LOCKED', '지금은 연습을 잠시 멈췄어요. 화면의 도움 안내를 먼저 확인해 주세요.')
    if action in CONSENT_ACTIONS and bridge.consent_required(s):
        fail(409, 'CONSENT_REQUIRED', 'AI로 이어 가려면 먼저 안내를 확인하고 동의해 주세요.')
    if action == 'state':
        destination = data.get('step')
        allowed_step(s, destination)
        draft = data.get('draft', {})
        fields = {'clarification': ('answer',), 'summary': SUMMARY_FIELDS, 'practice': ('message',), 'reflection': ('thought',), 'feedback': ()}[destination]
        if not isinstance(draft, dict) or set(draft)-set(fields) or any(not isinstance(v, str) for v in draft.values()):
            fail(422, 'INVALID_DRAFT', '저장할 입력 내용을 확인해 주세요.')
        s['drafts'].setdefault(destination, {}).update(draft)
        s['currentStep'] = destination
    elif action == 'consent':
        bridge.give_consent(s, data)
    elif action == 'support/messages':
        bridge.support_message(s, data)
        return 'support'
    elif action == 'support/resume':
        bridge.resume(s)
    elif action == 'clarification/questions':
        if step != 'clarification': fail(409, 'INVALID_STAGE', '상황 정리 화면에서 질문을 요청해 주세요.')
        messages = s['clarification']['messages']
        if messages and messages[-1]['role']=='assistant':
            fail(409, 'QUESTION_ALREADY_EXISTS', '현재 질문에 먼저 답변해 주세요.')
        return 'question'
    elif action == 'clarification/answers':
        if step != 'clarification': fail(409, 'INVALID_STAGE', '상황 정리 단계에서 답변해 주세요.')
        messages = s['clarification']['messages']
        question_id = text(data, 'questionId')
        if any(m.get('questionId')==question_id for m in messages): fail(409, 'ANSWER_ALREADY_SAVED', '이미 저장한 답변이에요.')
        if not messages or messages[-1]['id']!=question_id or messages[-1]['role']!='assistant': fail(409, 'QUESTION_NOT_CURRENT', '현재 질문을 확인해 주세요.')
        question = messages[-1]
        messages.append(new_message('user', text(data, 'content'), questionId=question_id))
        if question.get('kind') != 'safety_check':  # 다온의 안전 확인 질문에 한 답은 상황 답변으로 세지 않는다
            s['clarification']['answeredQuestionCount'] += 1
        s['summaryDirty'] = True
        s['drafts']['clarification'] = {'answer': ''}
    elif action == 'summary/generations':
        if step != 'clarification': fail(409, 'INVALID_STAGE', '상황 정리 단계에서 다시 정리해 주세요.')
        if s['clarification']['answeredQuestionCount'] < 3: fail(409, 'MIN_ANSWERS_REQUIRED', '답변을 세 개 이상 저장한 뒤 정리할 수 있어요.')
        return 'summary'
    elif action == 'summary':
        if step != 'summary': fail(409, 'INVALID_STAGE', '요약 화면에서 저장해 주세요.')
        value = {key: text(data, key, False) for key in SUMMARY_FIELDS}
        if s['summary']: s['summaryHistory'].append(s['summary'])
        s['summary'] = {**value, 'source': 'user_confirmed', 'revision': len(s['summaryHistory'])+1, 'updatedAt': now()}
        if s['summaryCandidate']:
            s['summaryCandidate']['confirmedRevision'] = s['summary']['revision']
        s['drafts']['summary'] = value
        s['summaryDirty'] = False
        if 'summary' not in s['completedSteps']: s['completedSteps'].append('summary')
        if bridge.summary_edits(s):  # 직접 고쳐 쓴 내용은 안전 분류를 먼저 거친다
            return 'check_summary'
    elif action == 'practice/start':
        if not s['summary']: fail(409, 'SUMMARY_REQUIRED', '확인한 요약을 먼저 저장해 주세요.')
        if not s['practice']['started']:
            s['practice']['started'] = True
        s['practice']['summarySnapshot'] = s['summary']
        s['practice']['finished'] = False
        s['currentStep'] = 'practice'
        if bridge.needs_goals(s):  # 확인한 요약이 바뀌면 연습 목표를 새로 제안한다
            return 'goals'
    elif action == 'practice/setup':
        if step!='practice' or not s['practice']['started'] or s['practice']['finished']: fail(409, 'INVALID_STAGE', '연습 화면에서 목표를 골라 주세요.')
        if bridge.needs_goals(s): fail(409, 'GOALS_NOT_READY', '연습 목표 제안을 먼저 받아 주세요.')
        if s['practice']['messages'] and s['practice']['messages'][-1]['role'] == 'user' and not bridge.practice_problem(s):
            fail(409, 'RESPONSE_PENDING', '이전 발화의 응답을 먼저 확인해 주세요.')
        s['practice']['setup'] = bridge.setup_choice(s, data)
        return 'setup'
    elif action == 'practice/messages':
        if step!='practice' or not s['practice']['started'] or s['practice']['finished']: fail(409, 'INVALID_STAGE', '연습을 시작한 뒤 메시지를 보내 주세요.')
        problem = bridge.practice_problem(s)
        if problem: fail(409, *problem)
        if s['practice']['messages'] and s['practice']['messages'][-1]['role'] == 'user':
            fail(409, 'RESPONSE_PENDING', '이전 발화의 응답을 먼저 확인해 주세요.')
        message = new_message('user', text(data, 'content'), responseStatus='pending')
        s['practice']['messages'].append(message)
        s['practice']['utteranceEvaluations'].append({'messageId': message['id'], 'status': 'not_configured', 'scores': None, 'modelVersion': None, 'rubricVersion': None})
        s['drafts']['practice'] = {'message': ''}
        # A changed conversation invalidates previous generated feedback.
        s['feedback'] = None
        return 'reply'
    elif action == 'practice/replies':
        if step!='practice' or not s['practice']['messages'] or s['practice']['messages'][-1]['role']!='user': fail(409, 'NO_PENDING_REPLY', '다시 받을 응답이 없어요.')
        problem = bridge.practice_problem(s)
        if problem: fail(409, *problem)
        return 'reply'
    elif action == 'practice/hints':
        if step!='practice' or not s['practice']['started'] or s['practice']['finished']: fail(409, 'INVALID_STAGE', '연습 중에 힌트를 받을 수 있어요.')
        problem = bridge.practice_problem(s)
        if problem: fail(409, *problem)
        if s['practice']['messages'] and s['practice']['messages'][-1]['role'] == 'user':
            fail(409, 'RESPONSE_PENDING', '이전 발화의 응답을 먼저 확인해 주세요.')
        return 'hint'
    elif action == 'practice/finish':
        if not s['practice']['started']: fail(409, 'INVALID_STAGE', '연습을 먼저 시작해 주세요.')
        s['practice']['finished'] = True
        s['currentStep'] = 'reflection'
        if 'practice' not in s['completedSteps']: s['completedSteps'].append('practice')
    elif action == 'reflection':
        if not s['practice']['finished']: fail(409, 'INVALID_STAGE', '연습을 마친 뒤 돌아볼 수 있어요.')
        previous = s['reflection']['thought']
        s['reflection']['thought'] = text(data, 'thought', False)
        s['drafts']['reflection'] = {'thought': s['reflection']['thought']}
        if s['reflection']['thought'].strip() and s['reflection']['thought'] != previous:
            return 'check_reflection'
    elif action == 'feedback/generations':
        if not s['practice']['finished']: fail(409, 'INVALID_STAGE', '연습을 마친 뒤 피드백을 요청해 주세요.')
        if not any(m['role']=='user' for m in s['practice']['messages']): fail(409, 'NO_PRACTICE_DATA', '대화 기록이 없어 분석할 수 없어요. 연습으로 돌아가 이야기를 나눠 주세요.')
        return 'feedback'
    elif action == 'complete':
        if not s['feedback']: fail(409, 'FEEDBACK_REQUIRED', '피드백을 먼저 확인해 주세요.')
        s['status'] = 'completed'
        s['completedAt'] = now()
        s['currentStep'] = 'feedback'
        s['completedSteps'] = list(STEPS)
    else:
        fail(404, 'NOT_FOUND', '요청을 찾을 수 없어요.')


def apply_result(s, task, result):
    """Store a finished AI task. The updated AI pipeline state travels with every result."""
    s['ai'] = result['ai']
    mode = result['mode']
    if task == 'question' and result.get('uncounted'):
        # 다온의 말을 되물은 답은 상황 답변이 아니므로 '저장한 답변' 수에서 뺀다
        asked = next((m for m in reversed(s['clarification']['messages']) if m['role']=='user'), None)
        if asked and asked.get('kind') != 'meta':
            asked['kind'] = 'meta'
            s['clarification']['answeredQuestionCount'] = max(0, s['clarification']['answeredQuestionCount']-1)
    if task in ('question', 'summary') and result.get('message'):
        s['clarification']['messages'].append(new_message('assistant', result['message']['content'], mode=mode, kind=result['message']['kind']))
    if task == 'summary' and result['summary']:
        s['summaryCandidate'] = {**result['summary'], 'source': 'ai_suggestion', 'mode': mode, 'createdAt': now()}
        if not s['summary']: s['drafts']['summary'] = dict(result['summary'])
        s['currentStep'] = 'summary'
        if 'clarification' not in s['completedSteps']: s['completedSteps'].append('clarification')
    elif task == 'setup' and result['opening']:
        practice = s['practice']
        if practice['messages']:  # 새 회차: 이전 연습 기록은 보관하고 새 대화로 시작한다
            practice.setdefault('history', []).append({'messages': practice['messages'], 'utteranceEvaluations': practice['utteranceEvaluations'], 'archivedAt': now()})
        practice['messages'] = [new_message('assistant', result['opening']['content'], mode=mode, kind='partner', action=result['opening']['action'])]
        practice['utteranceEvaluations'] = []
        s['feedback'] = None
    elif task == 'reply':
        message = next(m for m in reversed(s['practice']['messages']) if m['role']=='user')
        reply = result['reply']
        if reply:
            message['responseStatus'] = 'succeeded'
            s['practice']['messages'].append(new_message('assistant', reply['content'], replyTo=message['id'], mode=mode, kind=reply['kind'], action=reply.get('action', '')))
        else:
            message['responseStatus'] = 'held'  # 위기 신호로 연습을 멈췄다
    elif task == 'feedback':
        s['feedback'] = {**result['feedback'], 'mode': mode, 'createdAt': now()}
        s['currentStep'] = 'feedback'


def register(app, local_path):
    store = Store(local_path)
    router = APIRouter(prefix='/api/v1')

    def user(request):
        token = request.cookies.get(COOKIE, '')
        with store.connect() as db:
            row = db.execute('SELECT a.* FROM accounts a JOIN auth_tokens t ON a.id=t.user_id WHERE t.token_hash=? AND t.expires_at>?', (token_hash(token), now())).fetchone()
        if not row: fail(401, 'AUTH_REQUIRED', '로그인이 필요해요.')
        return profile(row)

    def login_cookie(db, request, response, user_id):
        token = secrets.token_urlsafe(32)
        expiry = (datetime.now(timezone.utc)+timedelta(days=7)).isoformat()
        db.execute('INSERT INTO auth_tokens (token_hash,user_id,expires_at) VALUES (?,?,?)', (token_hash(token), user_id, expiry))
        response.set_cookie(COOKIE, token, max_age=7*86400, httponly=True, secure=request.url.scheme=='https', samesite='strict', path='/api/v1')

    @router.get('/config')
    def config():
        return {'data': {'storage': 'postgres' if os.environ.get('DAON_DATABASE_URL') else 'local', **bridge.public_config(), 'evaluationStatus': 'not_configured', 'passwordMinLength': int(os.environ.get('DAON_PASSWORD_MIN_LENGTH', '8'))}}

    @router.post('/auth/{action}')
    async def auth(action: str, request: Request, response: Response):
        data = await body(request)
        with store.connect() as db:
            if action == 'logout':
                db.execute('DELETE FROM auth_tokens WHERE token_hash=?', (token_hash(request.cookies.get(COOKIE, '')),))
                response.delete_cookie(COOKIE, path='/api/v1')
                return {'data': {'loggedOut': True}}
            if action not in ('sign-up','login'): fail(404, 'NOT_FOUND', '요청을 찾을 수 없어요.')
            address = email(data)
            row = db.execute('SELECT * FROM accounts WHERE email=?', (address,)).fetchone()
            if action == 'sign-up':
                if row: fail(409, 'EMAIL_IN_USE', '이미 가입한 이메일이에요.')
                value = password(data)
                if value != text(data, 'passwordConfirmation'): fail(422, 'PASSWORD_MISMATCH', '비밀번호 확인이 일치하지 않아요.')
                # 가입할 때의 화면 언어를 계정의 앱 언어로 저장한다(헤더가 없으면 한국어)
                account = {'id': uuid.uuid4().hex, 'name': text(data, 'name'), 'email': address, 'appLanguage': i18n.request_language(request)}
                db.execute('INSERT INTO accounts (id,name,email,password_hash,app_language) VALUES (?,?,?,?,?)', (account['id'], account['name'], address, password_hash(value), account['appLanguage']))
            else:
                supplied = text(data, 'password')
                # Equal work for unknown and existing accounts.
                stored = row['password_hash'] if row else DUMMY_PASSWORD_HASH
                valid = password_matches(supplied, stored)
                if not row or not valid: fail(401, 'INVALID_CREDENTIALS', '이메일과 비밀번호를 확인해 주세요.')
                account = profile(row)
            login_cookie(db, request, response, account['id'])
        return {'data': account}

    @router.get('/me')
    def me(request: Request):
        return {'data': user(request)}

    @router.api_route('/me', methods=['PATCH','DELETE'])
    async def update_me(request: Request, response: Response):
        account, data = user(request), await body(request)
        with store.connect() as db:
            if request.method == 'DELETE':
                if data.get('confirmation') != 'DELETE': fail(422, 'CONFIRMATION_REQUIRED', '탈퇴 안내를 확인한 뒤 최종 확인해 주세요.')
                db.execute('DELETE FROM accounts WHERE id=?', (account['id'],))
                response.delete_cookie(COOKIE, path='/api/v1')
                return {'data': {'deleted': True}}
            address = email(data)
            other = db.execute('SELECT id FROM accounts WHERE email=? AND id<>?', (address, account['id'])).fetchone()
            if other: fail(409, 'EMAIL_IN_USE', '이미 가입한 이메일이에요.')
            name = text(data, 'name')
            db.execute('UPDATE accounts SET name=?,email=? WHERE id=?', (name,address,account['id']))
        return {'data': {**account, 'name': name, 'email': address}}

    @router.post('/me/password')
    async def change_password(request: Request, response: Response):
        account, data = user(request), await body(request)
        with store.connect() as db:
            row = db.execute('SELECT password_hash FROM accounts WHERE id=?', (account['id'],)).fetchone()
            if not row or not password_matches(text(data,'currentPassword'),row['password_hash']): fail(422,'INVALID_PASSWORD','현재 비밀번호를 확인해 주세요.')
            new = password(data,'newPassword')
            if new != text(data,'passwordConfirmation'): fail(422,'PASSWORD_MISMATCH','비밀번호 확인이 일치하지 않아요.')
            db.execute('UPDATE accounts SET password_hash=? WHERE id=?',(password_hash(new),account['id']))
            db.execute('DELETE FROM auth_tokens WHERE user_id=?',(account['id'],))
            login_cookie(db,request,response,account['id'])
        return {'data': {'changed': True}}

    def receipt(db, account, request, data):
        key = request.headers.get('idempotency-key')
        if not key: return None, None
        if len(key)>200: fail(400,'INVALID_REQUEST_KEY','요청 키를 확인해 주세요.')
        fingerprint = token_hash(request.url.path+json.dumps(data,sort_keys=True,ensure_ascii=False))
        old = db.execute('SELECT fingerprint,session_id FROM request_keys WHERE user_id=? AND request_key=?',(account['id'],key)).fetchone()
        if old:
            if old['fingerprint']!=fingerprint: fail(409,'IDEMPOTENCY_CONFLICT','이미 다른 요청에 사용한 키예요.')
            return load_session(db,account['id'],old['session_id']), None
        return None, (key,fingerprint)

    def record_receipt(db, account, receipt_data, session_id):
        if receipt_data:
            db.execute('INSERT INTO request_keys (user_id,request_key,fingerprint,session_id) VALUES (?,?,?,?)',(account['id'],*receipt_data,session_id))

    @router.get('/sessions')
    def sessions(request: Request, status: str | None = None):
        account,lang=user(request),i18n.request_language(request)
        if status and status not in ('in_progress','completed'): fail(422,'INVALID_STATUS','상태를 확인해 주세요.')
        with store.connect() as db:
            rows=db.execute('SELECT document FROM conversation_sessions WHERE user_id=? ORDER BY updated_at DESC,id DESC',(account['id'],)).fetchall()
            attach=counseling_summaries(db,account['id'],lang)  # 리포트 작성 완료·상담 신청 완료 표시
        result=[json.loads(row['document']) for row in rows]
        return {'data': [attach(present(s,lang)) for s in result if not status or s['status']==status]}

    @router.post('/sessions', status_code=201)
    async def create(request: Request):
        account,data,lang=user(request),await body(request),i18n.request_language(request)
        with store.connect() as db:
            old,key=receipt(db,account,request,data)
            if old: return {'data': present(old,lang)}
            s=document(text(data,'initialConcern'),bridge.start(data),lang)
            db.execute('INSERT INTO conversation_sessions (id,user_id,version,updated_at,document) VALUES (?,?,?,?,?)',(s['sessionId'],account['id'],1,s['updatedAt'],json.dumps(s,ensure_ascii=False)))
            record_receipt(db,account,key,s['sessionId'])
        return {'data': present(s,lang)}

    @router.delete('/sessions/{session_id}')
    async def delete_session(session_id: str, request: Request):
        account = user(request)
        await body(request)
        with store.connect() as db:
            removed = db.execute('DELETE FROM conversation_sessions WHERE id=? AND user_id=?',
                                 (session_id, account['id']))
            if removed.rowcount != 1:
                fail(404, 'SESSION_NOT_FOUND', '대화를 찾을 수 없어요.')
        return {'data': {'deleted': True}}

    def reviewed_session(account, session_id, data):
        with store.connect() as db:
            s = load_session(db, account['id'], session_id)
        if s['status'] != 'completed' or not s.get('summary') or s['summary'].get('source') != 'user_confirmed':
            fail(409, 'REPORT_NOT_READY', '상황 요약을 확인하고 대화를 완료한 뒤 리포트를 만들 수 있어요.')
        if data.get('confirmed') is not True:
            fail(422, 'REVIEW_REQUIRED', '초안에 넣을 내용을 먼저 확인해 주세요.')
        return s

    @router.post('/sessions/{session_id}/counselor-report')
    async def counselor_report(session_id: str, request: Request):
        account, data, lang = user(request), await body(request), i18n.request_language(request)
        s = reviewed_session(account, session_id, data)
        s['language'] = lang  # 초안은 지금 화면 언어로 만든다(저장하지 않는 사본)
        with texts.use(lang):
            context = report_context(data)
        result = await run_in_threadpool(generate_report, context, s)
        return {'data': result}

    # Registered before the generic /sessions/{id}/{action} route so that it is matched first.
    @router.post('/sessions/{session_id}/counselor-report/korean')
    async def counselor_report_korean(session_id: str, request: Request):
        """Korean version of the draft a user checked in another language: the counselor reads Korean."""
        account, data, lang = user(request), await body(request), i18n.request_language(request)
        s = reviewed_session(account, session_id, data)
        s['language'] = lang
        with texts.use(lang):
            sections = translation_sections(data)
        result = await run_in_threadpool(translate_report, sections, s)
        return {'data': result}

    # 상담 신청과 상담사 화면(backend/counseling.py). /sessions/{id}/counseling-report도 아래 일반 경로보다 먼저 등록한다.
    counseling_summaries = counseling.register(router, store, user=user, body=body, helpers=SimpleNamespace(
        now=now, fail=fail, text=text, email=email, load_session=load_session, token_hash=token_hash,
        password_matches=password_matches, DUMMY_PASSWORD_HASH=DUMMY_PASSWORD_HASH))

    @router.get('/sessions/{session_id}')
    @router.get('/sessions/{session_id}/{section:path}')
    def read(session_id: str, request: Request, section: str = ''):
        account=user(request)
        allowed={'','clarification','summary','practice/messages','practice/evaluations','reflection','feedback'}
        if section not in allowed: fail(404,'NOT_FOUND','요청을 찾을 수 없어요.')
        lang=i18n.request_language(request)
        with store.connect() as db:
            s=load_session(db,account['id'],session_id)
            attach=counseling_summaries(db,account['id'],lang)
        return {'data': attach(present(s,lang))}

    @router.api_route('/sessions/{session_id}/{action:path}',methods=['POST','PUT','PATCH'])
    async def change(session_id: str, action: str, request: Request):
        account,data,lang=user(request),await body(request),i18n.request_language(request)
        expected_method={'state':'PATCH','summary':'PUT','reflection':'PUT'}.get(action,'POST')
        if request.method!=expected_method: fail(405,'METHOD_NOT_ALLOWED','요청 방식을 확인해 주세요.')
        with store.connect() as db:
            old,key=receipt(db,account,request,data)
            if old: return {'data': present(old,lang)}
            s=load_session(db,account['id'],session_id)
            if s['status']=='completed': fail(409,'SESSION_COMPLETED','완료한 대화는 읽기 전용이에요.')
            if type(data.get('expectedVersion')) is not int or data['expectedVersion']!=s['version']: fail(409,'VERSION_CONFLICT','다른 화면에서 변경됐어요. 입력은 유지하고 최신 기록을 다시 열어 주세요.')
            if action == 'operations/reset':
                pending = s['pendingOperation']
                if not pending or (datetime.now(timezone.utc)-datetime.fromisoformat(pending['startedAt'])).total_seconds()<60:
                    fail(409,'OPERATION_IN_PROGRESS','처리를 기다린 뒤 다시 확인해 주세요.')
                s['pendingOperation'] = None
                s['lastError'] = {'code':'OPERATION_INTERRUPTED','message':'중단된 작업을 해제했어요. 필요하면 직접 다시 요청해 주세요.'}
                if pending['task']=='reply':
                    next(m for m in reversed(s['practice']['messages']) if m['role']=='user')['responseStatus']='failed'
                s['updatedAt'] = now()
                save_session(db,account['id'],s,s['version'])
                record_receipt(db,account,key,session_id)
                return {'data':present(s,lang)}
            if s['pendingOperation']: fail(409,'OPERATION_IN_PROGRESS','이전 요청을 처리하고 있어요. 잠시 후 기록을 다시 열어 주세요.')
            s['language']=lang  # 이번 요청에서 새로 만드는 AI 문장은 지금 화면 언어를 따른다
            with texts.use(lang):
                task=mutate(s,action,data)
            operation=uuid.uuid4().hex if task else None
            s['pendingOperation']={'id':operation,'task':task,'startedAt':now()} if task else None
            s['lastError']=None
            s['updatedAt']=now()
            previous=s['version']
            save_session(db,account['id'],s,previous)
            record_receipt(db,account,key,session_id)
        if task:
            result,error,response_status=None,None,502
            try:
                result=await run_in_threadpool(generate,task,s)
            except HTTPException as exc:
                error=exc.detail
                response_status=exc.status_code
            except Exception:
                error={'code':'AI_GENERATION_FAILED','message':'AI 결과를 받지 못했어요. 저장된 내용은 유지했어요.'}
            with store.connect() as db:
                current=load_session(db,account['id'],session_id)
                # Account deletion/cancellation never recreates the old record.
                if current['pendingOperation'] and current['pendingOperation']['id']==operation:
                    previous=current['version']
                    current['pendingOperation']=None
                    current['lastError']=error
                    if result:
                        apply_result(current,task,result)
                    elif task=='reply':
                        next(m for m in reversed(current['practice']['messages']) if m['role']=='user')['responseStatus']='failed'
                    save_session(db,account['id'],current,previous)
                s=current
            if error:
                return JSONResponse(status_code=response_status,content={'error':{**i18n.localize_error(error,lang),'requestId':uuid.uuid4().hex},'data':present(s,lang)})
        return {'data': present(s,lang)}

    app.include_router(router)
    return store
