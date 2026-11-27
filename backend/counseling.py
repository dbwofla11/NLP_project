"""Counseling applications: the app language saved per account, checked pre-counseling reports, sample counseling
centers, applications, and the counselor (center admin) screens.

교수님 피드백 패치(2026-11-27)의 사용자 유틸 기능이다. AI는 부르지 않는다. 기존 6단계 대화와 AI·페르소나 상태
(세션 문서의 `ai` 칸)는 읽기만 하고 바꾸지 않는다.

- 리포트: 대화마다 사용자가 검토한 한국어 리포트의 최신본을 버전과 함께 둔다(counseling_reports).
- 신청: 대화 한 건에 한 번 신청한다. 신청에는 제출 당시 리포트 사본을 저장해, 사용자가 리포트를 다시 고쳐도
  상담사는 제출본을 본다(counseling_applications).
- 상담사: 계정은 `python -m backend.counselors`로만 발급한다. 관리자 API는 로그인 세션마다 자격(활성)과 소속 센터를
  다시 확인하고 그 센터의 신청만 보여 준다(counselor_admins, admin_tokens).
"""
import json
import os
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response

from backend import i18n
from backend.ai import texts
from backend.ai.privacy import omit_contacts

ADMIN_COOKIE = 'daon_admin_v1'
ADMIN_PATH = '/api/v1/admin'
ADMIN_SESSION_HOURS = 12
LANGUAGES = ('ko', 'en')
STATUSES = ('NEW', 'REVIEWED')
SECTION_KEY = re.compile(r'focus|events|experience|unknowns|desired_support|addition_\d{1,2}')
# Counselor-facing headings. They match the Korean headings the screen exports (frontend/i18n.js 'report.heading.*').
REPORT_TITLE = '상담 전 준비 노트'
KOREAN_HEADINGS = {'focus': '상담에서 이야기하고 싶은 점', 'events': '무슨 일이 있었나',
                   'experience': '그때의 내 생각·감정·행동', 'unknowns': '아직 모르는 점',
                   'desired_support': '상담에서 받고 싶은 도움'}
ADDITION_HEADING = '직접 덧붙일 말'

# Sample centers for review (Figma '교수님 피드백' mockup). Set DAON_CLOSED_CENTERS=id,id to stop applications.
CENTERS = (
    {'id': 'daon-mind', 'sample': True, 'languages': ('ko', 'en'),
     'name': {'ko': '다온 마음상담센터', 'en': 'Daon Counseling Center'},
     'region': {'ko': '서울', 'en': 'Seoul'},
     'modes': {'ko': '대면 및 온라인 상담', 'en': 'In person and online'},
     'intro': {'ko': '외국인 이용자의 일상과 관계 고민을 함께 살펴봅니다.',
               'en': 'We look at everyday and relationship concerns together with international users.'},
     'guide': {'ko': '상담 방식과 가능 시간은 신청 후 센터에서 안내합니다.',
               'en': 'After you apply, the center will tell you how sessions work and when they are available.'}},
    {'id': 'together', 'sample': True, 'languages': ('ko', 'en'),
     'name': {'ko': '함께 상담센터', 'en': 'Together Counseling Center'},
     'region': {'ko': '서울', 'en': 'Seoul'},
     'modes': {'ko': '온라인 상담', 'en': 'Online'},
     'intro': {'ko': '학교생활과 대인관계 고민을 온라인으로 함께 나눕니다.',
               'en': 'We talk through school life and relationship concerns online.'},
     'guide': {'ko': '상담 방식과 가능 시간은 신청 후 센터에서 안내합니다.',
               'en': 'After you apply, the center will tell you how sessions work and when they are available.'}},
)


def center(center_id):
    return next((item for item in CENTERS if item['id'] == center_id), None)


def accepting(item):
    closed = {value.strip() for value in os.environ.get('DAON_CLOSED_CENTERS', '').split(',') if value.strip()}
    return item['id'] not in closed


def center_view(item, language):
    lang = texts.normalize(language)
    return {'id': item['id'], 'name': item['name'][lang], 'region': item['region'][lang], 'modes': item['modes'][lang],
            'languages': list(item['languages']), 'intro': item['intro'][lang], 'guide': item['guide'][lang],
            'sample': item['sample'], 'accepting': accepting(item)}


def center_name(center_id, language):
    item = center(center_id)
    return item['name'][texts.normalize(language)] if item else center_id


def heading(key):
    return ADDITION_HEADING if key.startswith('addition_') else KOREAN_HEADINGS[key]


def report_view(version, saved_at, document):
    return {'title': REPORT_TITLE, 'version': version, 'savedAt': saved_at, **document}


def _unique_violation(exc):
    return isinstance(exc, sqlite3.IntegrityError) or getattr(exc, 'sqlstate', None) == '23505'


def register(router, store, *, user, body, helpers):
    """Add the counseling and counselor routes. Call before the generic /sessions/{id}/{action} routes."""
    now, fail, text, email = helpers.now, helpers.fail, helpers.text, helpers.email
    load_session, token_hash = helpers.load_session, helpers.token_hash

    # ------------------------------------------------------------ app language (account preference)
    @router.patch('/me/preferences/language')
    async def save_language(request: Request):
        account, data = user(request), await body(request)
        value = data.get('appLanguage')
        if value not in LANGUAGES:
            fail(422, 'INVALID_LANGUAGE', '언어를 확인해 주세요.')
        with store.connect() as db:
            db.execute('UPDATE accounts SET app_language=? WHERE id=?', (value, account['id']))
        return {'data': {'appLanguage': value}}

    # ------------------------------------------------------------ checked report (versioned)
    def report_ready(s):
        if s['status'] != 'completed' or not s.get('summary') or s['summary'].get('source') != 'user_confirmed':
            fail(409, 'REPORT_NOT_READY', '상황 요약을 확인하고 대화를 완료한 뒤 리포트를 만들 수 있어요.')

    def report_document(data, request_language):
        sections = data.get('sections')
        if not isinstance(sections, list) or not 1 <= len(sections) <= 12:
            fail(422, 'INVALID_REPORT', '저장할 리포트 내용을 확인해 주세요.')
        authoring = data.get('language', request_language)
        if authoring not in LANGUAGES or not isinstance(data.get('translated', False), bool) \
                or data.get('mode') not in (None, 'ai', 'demo'):
            fail(422, 'INVALID_REPORT', '저장할 리포트 내용을 확인해 주세요.')
        result, seen = [], set()
        for item in sections:
            if not isinstance(item, dict) or not {'key', 'text'} <= set(item) <= {'key', 'text', 'original'} \
                    or not isinstance(item['key'], str) or not SECTION_KEY.fullmatch(item['key']) or item['key'] in seen \
                    or not isinstance(item['text'], str) or not isinstance(item.get('original', ''), str):
                fail(422, 'INVALID_REPORT', '저장할 리포트 내용을 확인해 주세요.')
            if len(item['text']) > 4000 or len(item.get('original', '')) > 4000:
                fail(422, 'INVALID_REPORT', '항목마다 4,000자 안쪽으로 적어 주세요.')
            seen.add(item['key'])
            with texts.use('ko'):  # 상담사가 읽는 한국어 본문에서 연락처를 지운다
                content = omit_contacts(item['text']).strip()
            with texts.use(authoring):
                original = omit_contacts(item.get('original', '')).strip()
            if content:
                result.append({'key': item['key'], 'heading': heading(item['key']), 'text': content,
                               **({'original': original} if original else {})})
        if not result:
            fail(422, 'EMPTY_REPORT', '리포트에 포함할 내용을 하나 이상 입력해 주세요.')
        return {'sections': result, 'language': authoring, 'translated': data.get('translated', False),
                'mode': data.get('mode')}

    def saved_report(db, user_id, session_id):
        row = db.execute('SELECT version, document, updated_at FROM counseling_reports WHERE session_id=? AND user_id=?',
                         (session_id, user_id)).fetchone()
        return report_view(row['version'], row['updated_at'], json.loads(row['document'])) if row else None

    @router.get('/sessions/{session_id}/counseling-report')
    def read_report(session_id: str, request: Request):
        account = user(request)
        with store.connect() as db:
            load_session(db, account['id'], session_id)  # 소유권
            report = saved_report(db, account['id'], session_id)
        if not report:
            fail(404, 'REPORT_NOT_FOUND', '저장한 상담 전 리포트가 없어요.')
        return {'data': report}

    @router.put('/sessions/{session_id}/counseling-report')
    async def save_report(session_id: str, request: Request):
        """Save the Korean report the user checked ('리포트 작성 완료'). Every save is a new version. No AI call."""
        account, data = user(request), await body(request)
        if data.get('confirmed') is not True:
            fail(422, 'REVIEW_REQUIRED', '리포트 내용을 확인한 뒤 저장해 주세요.')
        document = report_document(data, i18n.request_language(request))
        with store.connect() as db:
            report_ready(load_session(db, account['id'], session_id))
            stamp = now()
            row = db.execute(
                'INSERT INTO counseling_reports (session_id,user_id,version,document,updated_at) VALUES (?,?,1,?,?) '
                'ON CONFLICT (session_id) DO UPDATE SET version=counseling_reports.version+1, '
                'document=excluded.document, updated_at=excluded.updated_at RETURNING version',
                (session_id, account['id'], json.dumps(document, ensure_ascii=False), stamp)).fetchone()
        return {'data': report_view(row['version'], stamp, document)}

    # ------------------------------------------------------------ centers
    @router.get('/counseling-centers')
    def centers(request: Request):
        user(request)
        lang = i18n.request_language(request)
        return {'data': [center_view(item, lang) for item in CENTERS if accepting(item)]}

    @router.get('/counseling-centers/{center_id}')
    def center_detail(center_id: str, request: Request):
        user(request)
        item = center(center_id)
        if not item:
            fail(404, 'CENTER_NOT_FOUND', '상담센터를 찾을 수 없어요.')
        return {'data': center_view(item, i18n.request_language(request))}

    # ------------------------------------------------------------ applications (user)
    def application_view(row, language):
        return {'id': row['id'], 'sessionId': row['session_id'], 'centerId': row['center_id'],
                'centerName': center_name(row['center_id'], language), 'preferredLanguage': row['preferred_language'],
                'reportVersion': row['report_version'], 'submittedAt': row['created_at']}

    def eligible(db, user_id):
        rows = db.execute(
            'SELECT s.document, r.version, r.document AS report, r.updated_at FROM conversation_sessions s '
            'JOIN counseling_reports r ON r.session_id=s.id WHERE s.user_id=? AND r.user_id=? AND NOT EXISTS '
            '(SELECT 1 FROM counseling_applications a WHERE a.session_id=s.id) ORDER BY r.updated_at DESC, s.id DESC',
            (user_id, user_id)).fetchall()
        result = []
        for row in rows:
            s = json.loads(row['document'])
            if s['status'] == 'completed':
                result.append({'sessionId': s['sessionId'], 'title': s['title'],
                               'completedAt': s.get('completedAt') or s['updatedAt'],
                               'report': report_view(row['version'], row['updated_at'], json.loads(row['report']))})
        return result

    @router.get('/me/counseling/eligible-conversations')
    def eligible_conversations(request: Request):
        account = user(request)
        with store.connect() as db:
            return {'data': eligible(db, account['id'])}

    def find_application(db, user_id, key, session_id):
        if key:
            row = db.execute('SELECT * FROM counseling_applications WHERE user_id=? AND request_key=?',
                             (user_id, key)).fetchone()
            if row:
                return row
        return db.execute('SELECT * FROM counseling_applications WHERE user_id=? AND session_id=?',
                          (user_id, session_id)).fetchone()

    def replay(row, key, wanted):
        """The stored application for a retried request with the same key, or a conflict."""
        if key and row['request_key'] == key:
            if (row['session_id'], row['center_id'], row['report_version'], row['preferred_language']) != wanted:
                fail(409, 'IDEMPOTENCY_CONFLICT', '이미 다른 요청에 사용한 키예요.')
            return row
        fail(409, 'ALREADY_APPLIED', '이미 상담을 신청한 대화예요.')

    @router.post('/me/counseling/applications', status_code=201)
    async def apply(request: Request):
        """One application per conversation. The server checks the owner, the report version and the center again,
        and stores the report as submitted. A retry with the same Idempotency-Key gets the first response."""
        account, data = user(request), await body(request)
        lang = i18n.request_language(request)
        key = request.headers.get('idempotency-key')
        if key is not None and not 0 < len(key) <= 200:
            fail(400, 'INVALID_REQUEST_KEY', '요청 키를 확인해 주세요.')
        session_id, center_id = data.get('sessionId'), data.get('centerId')
        version, preferred = data.get('reportVersion'), data.get('preferredLanguage')
        if not isinstance(session_id, str) or not isinstance(center_id, str) or type(version) is not int:
            fail(422, 'INVALID_APPLICATION', '신청할 대화와 리포트 버전을 확인해 주세요.')
        if preferred not in LANGUAGES:
            fail(422, 'INVALID_LANGUAGE', '상담 희망 언어를 확인해 주세요.')
        wanted = (session_id, center_id, version, preferred)
        try:
            with store.connect() as db:
                existing = find_application(db, account['id'], key, session_id)
                if existing:
                    return {'data': application_view(replay(existing, key, wanted), lang)}
                item = center(center_id)
                if not item:
                    fail(404, 'CENTER_NOT_FOUND', '상담센터를 찾을 수 없어요.')
                if not accepting(item):
                    fail(409, 'CENTER_NOT_ACCEPTING', '이 상담센터는 지금 신청을 받지 않아요.')
                s = load_session(db, account['id'], session_id)
                report = saved_report(db, account['id'], session_id)
                if s['status'] != 'completed' or not report:
                    fail(409, 'REPORT_NOT_FOUND', '리포트 작성을 완료한 대화만 신청할 수 있어요.')
                if report['version'] != version:
                    raise HTTPException(409, {'code': 'REPORT_CHANGED', 'currentVersion': report['version'],
                                              'message': '미리 본 뒤에 리포트가 바뀌었어요. 최신 리포트를 다시 확인해 주세요.'})
                row = {'id': uuid.uuid4().hex, 'user_id': account['id'], 'session_id': session_id,
                       'center_id': center_id, 'request_key': key, 'preferred_language': preferred,
                       'applicant_name': account['name'], 'report_version': version,
                       'report': json.dumps(report, ensure_ascii=False), 'status': 'NEW', 'created_at': now()}
                db.execute(f'INSERT INTO counseling_applications ({",".join(row)}) VALUES ({",".join("?" * len(row))})',
                           tuple(row.values()))
            return {'data': application_view(row, lang)}
        except HTTPException:
            raise
        except Exception as exc:
            if not _unique_violation(exc):
                raise
            with store.connect() as db:  # 동시에 들어온 같은 신청: 먼저 저장된 한 건만 남는다
                existing = find_application(db, account['id'], key, session_id)
            if not existing:
                raise
            return {'data': application_view(replay(existing, key, wanted), lang)}

    def summaries(db, user_id, language):
        """Report and application state per conversation for the home cards ('리포트 작성 완료', '상담 신청 완료')."""
        reports = {row['session_id']: {'version': row['version'], 'savedAt': row['updated_at']} for row in
                   db.execute('SELECT session_id, version, updated_at FROM counseling_reports WHERE user_id=?',
                              (user_id,)).fetchall()}
        applications = {row['session_id']: application_view(row, language) for row in
                        db.execute('SELECT * FROM counseling_applications WHERE user_id=?', (user_id,)).fetchall()}
        return lambda s: {**s, 'counseling': {'report': reports.get(s['sessionId']),
                                              'application': applications.get(s['sessionId'])}}

    # ------------------------------------------------------------ counselor (center admin)
    def admin(request):
        token = request.cookies.get(ADMIN_COOKIE, '')
        with store.connect() as db:
            row = db.execute('SELECT a.id, a.name, a.email, c.center_id, c.active FROM admin_tokens t '
                             'JOIN accounts a ON a.id=t.user_id JOIN counselor_admins c ON c.user_id=a.id '
                             'WHERE t.token_hash=? AND t.expires_at>?', (token_hash(token), now())).fetchone()
        if not row:
            fail(401, 'ADMIN_AUTH_REQUIRED', '상담사 로그인이 필요해요.')
        if not row['active'] or not center(row['center_id']):
            fail(403, 'COUNSELOR_INACTIVE', '상담사 자격이 확인되지 않아요. 센터에 문의해 주세요.')
        return {'id': row['id'], 'name': row['name'], 'email': row['email'], 'centerId': row['center_id']}

    def admin_view(counselor, language):
        return {**counselor, 'centerName': center_name(counselor['centerId'], language)}

    @router.post('/admin/auth/login')
    async def admin_login(request: Request, response: Response):
        data = await body(request)
        address, supplied = email(data), text(data, 'password')
        with store.connect() as db:
            row = db.execute('SELECT a.*, c.center_id, c.active FROM accounts a LEFT JOIN counselor_admins c '
                             'ON c.user_id=a.id WHERE a.email=?', (address,)).fetchone()
            valid = helpers.password_matches(supplied, row['password_hash'] if row else helpers.DUMMY_PASSWORD_HASH)
            if not row or not valid:
                fail(401, 'INVALID_CREDENTIALS', '이메일과 비밀번호를 확인해 주세요.')
            if not row['center_id']:
                fail(403, 'NOT_COUNSELOR', '상담사 계정으로 등록되지 않았어요.')
            if not row['active'] or not center(row['center_id']):
                fail(403, 'COUNSELOR_INACTIVE', '상담사 자격이 확인되지 않아요. 센터에 문의해 주세요.')
            token = secrets.token_urlsafe(32)
            expiry = (datetime.now(timezone.utc) + timedelta(hours=ADMIN_SESSION_HOURS)).isoformat()
            db.execute('INSERT INTO admin_tokens (token_hash,user_id,expires_at) VALUES (?,?,?)',
                       (token_hash(token), row['id'], expiry))
        response.set_cookie(ADMIN_COOKIE, token, max_age=ADMIN_SESSION_HOURS * 3600, httponly=True,
                            secure=request.url.scheme == 'https', samesite='strict', path=ADMIN_PATH)
        counselor = {'id': row['id'], 'name': row['name'], 'email': row['email'], 'centerId': row['center_id']}
        return {'data': admin_view(counselor, i18n.request_language(request))}

    @router.post('/admin/auth/logout')
    async def admin_logout(request: Request, response: Response):
        await body(request)
        with store.connect() as db:
            db.execute('DELETE FROM admin_tokens WHERE token_hash=?', (token_hash(request.cookies.get(ADMIN_COOKIE, '')),))
        response.delete_cookie(ADMIN_COOKIE, path=ADMIN_PATH)
        return {'data': {'loggedOut': True}}

    @router.get('/admin/me')
    def admin_me(request: Request):
        return {'data': admin_view(admin(request), i18n.request_language(request))}

    def admin_application(row, reviewer=None):
        view = {'id': row['id'], 'applicantName': row['applicant_name'], 'preferredLanguage': row['preferred_language'],
                'status': row['status'], 'submittedAt': row['created_at'], 'reviewedAt': row['reviewed_at']}
        if reviewer is not None:
            view['reviewedBy'] = reviewer
        return view

    @router.get('/admin/counseling/applications')
    def admin_applications(request: Request, status: str | None = None):
        counselor = admin(request)
        if status is not None and status not in STATUSES:
            fail(422, 'INVALID_STATUS', '상태를 확인해 주세요.')
        query = 'SELECT * FROM counseling_applications WHERE center_id=?' + (' AND status=?' if status else '')
        with store.connect() as db:
            rows = db.execute(query + ' ORDER BY created_at DESC, id DESC',
                              (counselor['centerId'], *([status] if status else []))).fetchall()
        return {'data': [admin_application(row) for row in rows]}

    def center_application(db, counselor, application_id):
        row = db.execute('SELECT p.*, r.name AS reviewer FROM counseling_applications p LEFT JOIN accounts r '
                         'ON r.id=p.reviewed_by WHERE p.id=? AND p.center_id=?',
                         (application_id, counselor['centerId'])).fetchone()
        if not row:  # 다른 센터의 신청도 같은 응답(없음)이다
            fail(404, 'APPLICATION_NOT_FOUND', '신청을 찾을 수 없어요.')
        return row

    @router.get('/admin/counseling/applications/{application_id}')
    def admin_application_detail(application_id: str, request: Request):
        counselor = admin(request)
        with store.connect() as db:
            row = center_application(db, counselor, application_id)
        return {'data': {**admin_application(row, row['reviewer']), 'reportVersion': row['report_version'],
                         'report': json.loads(row['report'])}}

    @router.patch('/admin/counseling/applications/{application_id}/status')
    async def admin_review(application_id: str, request: Request):
        """Mark as reviewed. The first reviewer and time stay when it is sent again."""
        counselor, data = admin(request), await body(request)
        if data.get('status') != 'REVIEWED':
            fail(422, 'INVALID_STATUS', '바꿀 상태를 확인해 주세요.')
        with store.connect() as db:
            center_application(db, counselor, application_id)
            db.execute("UPDATE counseling_applications SET status='REVIEWED', reviewed_at=COALESCE(reviewed_at, ?), "
                       'reviewed_by=COALESCE(reviewed_by, ?) WHERE id=? AND center_id=?',
                       (now(), counselor['id'], application_id, counselor['centerId']))
            row = center_application(db, counselor, application_id)
        return {'data': admin_application(row, row['reviewer'])}

    return summaries
