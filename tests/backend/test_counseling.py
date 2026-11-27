"""상담 신청 패치(교수님 피드백, 2026-11-27): 계정 언어 저장, 리포트 작성 완료, 상담센터 신청, 상담사 화면.

기능명세 5.2의 사용자 기능·API 통합 테스트를 임시 SQLite 테스트 DB에 연결한 API로 실행한다. 외부 호출은 없다.
AI 요청과 페르소나 상태가 그대로인지는 tests/backend/test_persona_regression.py가 패치 전 기록과 비교한다.
"""
import argparse
import contextlib
import io
import os
import sqlite3
import threading
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import server
from backend.ai import llm
from backend.web import counselors
from backend.web.store import Store, load_session
from tests.backend.test_ai_workflow import AIWorkflowTestCase, EN_HEADERS, FakeModel

MESSAGES = ('어제 회의 일정이 갑자기 바뀌어서 저는 당황했어요.', '다음에는 하루 전에 알려 주실 수 있을까요?')
SECTIONS = [{'key': 'focus', 'text': '회의 일정 변경을 미리 안내받는 방법을 상담하고 싶어요.'},
            {'key': 'events', 'text': '회의 일정이 갑자기 바뀌어 준비 시간이 부족했어요.'}]


class CounselingTestCase(AIWorkflowTestCase):
    def setUp(self):
        super().setUp()
        os.environ['DAON_DB'] = server.DB  # 상담사 발급 명령도 같은 테스트 DB를 쓴다(환경은 테스트 뒤 복원된다)

    def api(self, method, path, data=None, status=200, client=None, headers=None):
        response = (client or self.client).request(method, '/api/v1' + path, headers=headers or self.headers, json=data)
        self.assertEqual(response.status_code, status, response.text)
        body = response.json()
        return body['data'] if 'data' in body else body['error']

    def finished(self, concern=None):
        """A completed conversation (rule-based demo model)."""
        return self.completed(MESSAGES, self.change(self.create(concern), 'clarification/questions'))

    def save_report(self, s, sections=None, status=200, client=None, headers=None, **extra):
        return self.api('PUT', f"/sessions/{s['sessionId']}/counseling-report",
                        {'confirmed': True, 'sections': SECTIONS if sections is None else sections, **extra},
                        status=status, client=client, headers=headers)

    def apply(self, s, version, center='daon-mind', preferred='ko', key=None, status=201, client=None, headers=None):
        headers = {**(headers or self.headers), **({'Idempotency-Key': key} if key else {})}
        return self.api('POST', '/me/counseling/applications', {'sessionId': s['sessionId'], 'centerId': center,
                                                                'reportVersion': version, 'preferredLanguage': preferred},
                        status=status, client=client, headers=headers)

    def submitted(self, preferred='en'):
        s = self.finished()
        report = self.save_report(s)
        return s, self.apply(s, report['version'], preferred=preferred)

    def counselor(self, email, center='daon-mind', name='상담사'):
        """Issue a counselor account with the management command and log in on a separate client."""
        with patch('sys.stdin', io.StringIO('password123\n')), contextlib.redirect_stdout(io.StringIO()):
            counselors.add(argparse.Namespace(center=center, email=email, name=name, password_stdin=True))
        client = TestClient(server.app)
        self.addCleanup(client.close)
        self.api('POST', '/admin/auth/login', {'email': email, 'password': 'password123'}, client=client)
        return client

    def guest(self):
        client = TestClient(server.app)
        self.addCleanup(client.close)
        return client


class LanguagePreferenceTests(CounselingTestCase):
    def test_the_app_language_is_saved_on_the_account_and_applied_after_login(self):
        self.assertEqual(self.api('GET', '/me')['appLanguage'], 'ko')  # 기존·신규 계정의 기본값
        self.assertEqual(self.api('PATCH', '/me/preferences/language', {'appLanguage': 'en'}), {'appLanguage': 'en'})
        self.assertEqual(self.api('GET', '/me')['appLanguage'], 'en')
        self.api('POST', '/auth/logout', {})
        account = self.api('POST', '/auth/login', {'email': 'ai@example.com', 'password': 'password123'})
        self.assertEqual(account['appLanguage'], 'en')  # 다시 로그인해도 계정에 저장된 언어
        error = self.api('PATCH', '/me/preferences/language', {'appLanguage': 'fr'}, status=422, headers=EN_HEADERS)
        self.assertEqual((error['code'], error['message']), ('INVALID_LANGUAGE', 'Please check the language.'))
        self.assertEqual(self.api('GET', '/me')['appLanguage'], 'en')  # 실패한 저장은 언어를 바꾸지 않는다
        account = self.api('POST', '/auth/sign-up', {'name': 'Alex', 'email': 'alex@example.com', 'password': 'password123',
                                                     'passwordConfirmation': 'password123'}, client=self.guest(),
                           headers=EN_HEADERS)
        self.assertEqual(account['appLanguage'], 'en')  # 영어 화면에서 가입하면 영어로 저장한다

    def test_an_existing_database_gets_the_language_column(self):
        path = Path(server.DB).with_name(f'legacy-{uuid.uuid4().hex}.db')
        self.addCleanup(path.unlink, missing_ok=True)
        raw = sqlite3.connect(path)
        raw.execute('CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, '
                    'password_hash TEXT NOT NULL)')
        raw.execute("INSERT INTO accounts VALUES ('old', '이전 회원', 'old@example.com', 'x')")
        raw.commit()
        raw.close()
        with Store(lambda: str(path)).connect() as db:
            row = db.execute('SELECT app_language FROM accounts WHERE id=?', ('old',)).fetchone()
        self.assertEqual(row['app_language'], 'ko')


class ReportTests(CounselingTestCase):
    def test_the_checked_report_is_saved_with_a_new_version_each_time(self):
        progress = self.change(self.create(), 'clarification/questions')
        self.assertEqual(self.save_report(progress, status=409)['code'], 'REPORT_NOT_READY')
        s = self.finished()
        path = f"/sessions/{s['sessionId']}/counseling-report"
        self.assertEqual(self.api('GET', path, status=404)['code'], 'REPORT_NOT_FOUND')
        self.assertEqual(self.save_report(s, status=422, confirmed=False)['code'], 'REVIEW_REQUIRED')
        for sections in ([], [{'key': 'title', 'text': 'x'}], [{'key': 'focus', 'text': 'x', 'extra': 1}],
                         [{'key': 'focus', 'text': 'x'}] * 2, [{'key': 'focus', 'text': 'x' * 4001}]):
            self.assertEqual(self.save_report(s, sections, status=422)['code'], 'INVALID_REPORT')
        self.assertEqual(self.save_report(s, [{'key': 'focus', 'text': '  '}], status=422)['code'], 'EMPTY_REPORT')
        added = {'key': 'addition_0', 'text': '연락은 dawn@example.com 으로 주세요.', 'original': 'Email dawn@example.com'}
        first = self.save_report(s, SECTIONS + [added], language='en', translated=True, mode='demo')
        self.assertEqual((first['version'], first['title'], first['language']), (1, '상담 전 준비 노트', 'en'))
        self.assertEqual([item['heading'] for item in first['sections']],
                         ['상담에서 이야기하고 싶은 점', '무슨 일이 있었나', '직접 덧붙일 말'])  # 상담사가 읽는 한국어 제목
        self.assertEqual(first['sections'][2]['text'], '연락은 [이메일 생략] 으로 주세요.')
        self.assertEqual(first['sections'][2]['original'], 'Email [email removed]')
        self.assertEqual(self.save_report(s, SECTIONS[:1])['version'], 2)
        self.assertEqual(self.api('GET', path)['version'], 2)
        card = next(item for item in self.api('GET', '/sessions') if item['sessionId'] == s['sessionId'])
        self.assertEqual(card['counseling']['report']['version'], 2)  # 홈: 리포트 작성 완료
        self.assertIsNone(card['counseling']['application'])
        other = self.guest()
        self.api('POST', '/auth/sign-up', {'name': '다른 회원', 'email': 'other@example.com', 'password': 'password123',
                                           'passwordConfirmation': 'password123'}, client=other)
        self.assertEqual(self.save_report(s, client=other, status=404)['code'], 'SESSION_NOT_FOUND')
        self.assertEqual(self.api('GET', path, client=other, status=404)['code'], 'SESSION_NOT_FOUND')


class CenterTests(CounselingTestCase):
    def test_centers_follow_the_screen_language_and_a_closed_center_takes_no_applications(self):
        centers = self.api('GET', '/counseling-centers')
        self.assertEqual([item['id'] for item in centers], ['daon-mind', 'together'])
        self.assertEqual((centers[0]['name'], centers[0]['region'], centers[0]['modes'], centers[0]['languages']),
                         ('다온 마음상담센터', '서울', '대면 및 온라인 상담', ['ko', 'en']))
        self.assertTrue(centers[0]['sample'] and centers[0]['accepting'] and centers[0]['intro'] and centers[0]['guide'])
        self.assertEqual(self.api('GET', '/counseling-centers/daon-mind', headers=EN_HEADERS)['name'],
                         'Daon Counseling Center')
        self.assertEqual(self.api('GET', '/counseling-centers/nowhere', status=404)['code'], 'CENTER_NOT_FOUND')
        s = self.finished()
        report = self.save_report(s)
        with patch.dict(os.environ, {'DAON_CLOSED_CENTERS': 'daon-mind'}):  # 센터가 접수를 중단했다
            self.assertEqual([item['id'] for item in self.api('GET', '/counseling-centers')], ['together'])
            self.assertFalse(self.api('GET', '/counseling-centers/daon-mind')['accepting'])
            self.assertEqual(self.apply(s, report['version'], status=409)['code'], 'CENTER_NOT_ACCEPTING')
        self.assertEqual(self.apply(s, report['version'])['centerName'], '다온 마음상담센터')


class ApplicationTests(CounselingTestCase):
    def test_only_a_completed_conversation_with_a_saved_report_can_apply_and_only_once(self):
        ready = self.finished()
        report = self.save_report(ready)
        unsaved = self.finished()
        progress = self.change(self.create('진행 중인 대화'), 'clarification/questions')
        eligible = self.api('GET', '/me/counseling/eligible-conversations')
        self.assertEqual([item['sessionId'] for item in eligible], [ready['sessionId']])  # 탭 진입: 직접 고른다
        self.assertEqual(eligible[0]['report']['sections'][0]['text'], SECTIONS[0]['text'])  # 한국어 미리보기
        self.assertTrue(eligible[0]['completedAt'])
        self.assertEqual(self.apply(unsaved, 1, status=409)['code'], 'REPORT_NOT_FOUND')
        self.assertEqual(self.apply(progress, 1, status=409)['code'], 'REPORT_NOT_FOUND')
        self.assertEqual(self.apply(ready, report['version'], preferred='fr', status=422)['code'], 'INVALID_LANGUAGE')
        self.assertEqual(self.apply(ready, '1', status=422)['code'], 'INVALID_APPLICATION')
        application = self.apply(ready, report['version'], preferred='en')
        self.assertEqual((application['centerName'], application['preferredLanguage'], application['reportVersion']),
                         ('다온 마음상담센터', 'en', 1))
        self.assertEqual(self.api('GET', '/me/counseling/eligible-conversations'), [])
        cards = {item['sessionId']: item['counseling'] for item in self.api('GET', '/sessions', headers=EN_HEADERS)}
        self.assertEqual(cards[ready['sessionId']]['application']['centerName'], 'Daon Counseling Center')
        self.assertEqual(cards[ready['sessionId']]['application']['submittedAt'], application['submittedAt'])
        self.assertEqual((cards[unsaved['sessionId']]['report'], cards[unsaved['sessionId']]['application']), (None, None))
        self.assertEqual(cards[progress['sessionId']], {'report': None, 'application': None})
        error = self.apply(ready, report['version'], center='together', status=409, headers=EN_HEADERS)
        self.assertEqual((error['code'], error['message']),
                         ('ALREADY_APPLIED', 'You have already applied for counseling with this conversation.'))

    def test_a_report_changed_after_the_preview_is_not_submitted(self):
        s = self.finished()
        self.save_report(s)
        preview = self.api('GET', '/me/counseling/eligible-conversations')[0]['report']
        second = self.save_report(s, SECTIONS[:1])  # 다른 탭에서 버전 2를 저장
        error = self.apply(s, preview['version'], status=409)
        self.assertEqual((error['code'], error['currentVersion']), ('REPORT_CHANGED', 2))
        self.assertEqual(len(self.api('GET', '/me/counseling/eligible-conversations')), 1)  # 신청은 생기지 않았다
        self.assertEqual(self.apply(s, second['version'])['reportVersion'], 2)

    def test_double_clicks_and_retries_after_a_lost_response_store_one_application(self):
        s = self.finished()
        report = self.save_report(s)
        first = self.apply(s, report['version'], key='key-1')
        self.assertEqual(self.apply(s, report['version'], key='key-1'), first)  # 같은 키: 최초 성공 응답
        self.assertEqual(self.apply(s, report['version'], preferred='en', key='key-1', status=409)['code'],
                         'IDEMPOTENCY_CONFLICT')
        other = self.finished()
        version = self.save_report(other)['version']
        statuses = []

        def submit(index):
            client = TestClient(server.app)
            client.cookies = self.client.cookies
            with client:
                response = client.post('/api/v1/me/counseling/applications',
                                       headers={**self.headers, 'Idempotency-Key': f'race-{index}'},
                                       json={'sessionId': other['sessionId'], 'centerId': 'daon-mind',
                                             'reportVersion': version, 'preferredLanguage': 'ko'})
            statuses.append(response.status_code)
        threads = [threading.Thread(target=submit, args=(index,)) for index in range(4)]  # 같은 대화를 동시에 제출
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(statuses), [201, 409, 409, 409])
        with server.workflow_store.connect() as db:
            count = db.execute('SELECT COUNT(*) AS n FROM counseling_applications WHERE session_id=?',
                               (other['sessionId'],)).fetchone()['n']
        self.assertEqual(count, 1)

    def test_deleting_the_conversation_or_the_account_removes_its_report_and_application(self):
        s, application = self.submitted()
        admin = self.counselor('counselor@example.com')
        response = self.client.request('DELETE', f"/api/v1/sessions/{s['sessionId']}", headers=self.headers, json={})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.api('GET', '/admin/counseling/applications', client=admin), [])
        with server.workflow_store.connect() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM counseling_reports WHERE session_id=?', (s['sessionId'],)).fetchone())
        self.submitted()
        self.assertEqual(len(self.api('GET', '/admin/counseling/applications', client=admin)), 1)
        self.api('DELETE', '/me', {'confirmation': 'DELETE'})
        self.assertEqual(self.api('GET', '/admin/counseling/applications', client=admin), [])


class CounselorTests(CounselingTestCase):
    def test_the_counselor_sees_the_report_as_submitted(self):
        s, application = self.submitted()
        self.save_report(s, [{'key': 'focus', 'text': '제출한 뒤에 고친 내용'}])  # 제출 후 버전 2로 수정
        admin = self.counselor('counselor@example.com', name='김상담')
        me = self.api('GET', '/admin/me', client=admin)
        self.assertEqual((me['name'], me['centerId'], me['centerName']), ('김상담', 'daon-mind', '다온 마음상담센터'))
        listed = self.api('GET', '/admin/counseling/applications', client=admin)
        self.assertEqual([(item['id'], item['applicantName'], item['preferredLanguage'], item['status']) for item in listed],
                         [(application['id'], '사용자', 'en', 'NEW')])
        detail = self.api('GET', f"/admin/counseling/applications/{application['id']}", client=admin)
        self.assertEqual((detail['reportVersion'], detail['report']['title']), (1, '상담 전 준비 노트'))
        self.assertEqual([item['text'] for item in detail['report']['sections']], [item['text'] for item in SECTIONS])
        latest = self.api('GET', f"/sessions/{s['sessionId']}/counseling-report")
        self.assertEqual((latest['version'], latest['sections'][0]['text']), (2, '제출한 뒤에 고친 내용'))  # 사용자는 최신본

    def test_only_counselors_of_the_center_see_and_review_its_applications(self):
        s, application = self.submitted()
        path = f"/admin/counseling/applications/{application['id']}"
        mine = self.counselor('mine@example.com', 'daon-mind', '김상담')
        other = self.counselor('other@example.com', 'together', '이상담')
        self.assertEqual(self.api('GET', path, client=other, status=404)['code'], 'APPLICATION_NOT_FOUND')
        self.assertEqual(self.api('GET', '/admin/counseling/applications', client=other), [])
        self.assertEqual(self.api('PATCH', path + '/status', {'status': 'REVIEWED'}, client=other, status=404)['code'],
                         'APPLICATION_NOT_FOUND')
        self.assertEqual(self.api('GET', path, status=401)['code'], 'ADMIN_AUTH_REQUIRED')  # 일반 이용자
        self.assertEqual(self.api('POST', '/admin/auth/login', {'email': 'ai@example.com', 'password': 'password123'},
                                  client=self.guest(), status=403)['code'], 'NOT_COUNSELOR')
        self.assertEqual(self.api('POST', '/admin/auth/login', {'email': 'mine@example.com', 'password': 'wrong-password'},
                                  client=self.guest(), status=401)['code'], 'INVALID_CREDENTIALS')
        self.assertEqual(self.api('GET', path, client=mine)['status'], 'NEW')  # 상세 조회만으로는 새 신청
        reviewed = self.api('PATCH', path + '/status', {'status': 'REVIEWED'}, client=mine)
        self.assertEqual((reviewed['status'], reviewed['reviewedBy']), ('REVIEWED', '김상담'))
        self.assertTrue(reviewed['reviewedAt'])
        again = self.api('PATCH', path + '/status', {'status': 'REVIEWED'}, client=mine)
        self.assertEqual(again['reviewedAt'], reviewed['reviewedAt'])  # 다시 보내도 최초 확인 시각을 유지
        self.assertEqual(self.api('PATCH', path + '/status', {'status': 'NEW'}, client=mine, status=422)['code'],
                         'INVALID_STATUS')
        filtered = {status: [item['id'] for item in
                             self.api('GET', f'/admin/counseling/applications?status={status}', client=mine)]
                    for status in ('NEW', 'REVIEWED')}
        self.assertEqual(filtered, {'NEW': [], 'REVIEWED': [application['id']]})
        self.assertEqual(self.api('GET', '/admin/counseling/applications?status=DONE', client=mine, status=422)['code'],
                         'INVALID_STATUS')
        card = next(item for item in self.api('GET', '/sessions') if item['sessionId'] == s['sessionId'])
        self.assertEqual(card['counseling']['application']['submittedAt'], application['submittedAt'])
        self.assertNotIn('status', card['counseling']['application'])  # 센터의 확인 여부는 이용자 화면과 별도
        with contextlib.redirect_stdout(io.StringIO()):
            counselors.set_active(argparse.Namespace(email='mine@example.com'), False)
        self.assertEqual(self.api('GET', path, client=mine, status=401)['code'], 'ADMIN_AUTH_REQUIRED')  # 세션도 닫힌다
        self.assertEqual(self.api('POST', '/admin/auth/login', {'email': 'mine@example.com', 'password': 'password123'},
                                  client=mine, status=403)['code'], 'COUNSELOR_INACTIVE')
        self.api('POST', '/admin/auth/logout', {}, client=other)
        self.assertEqual(self.api('GET', '/admin/me', client=other, status=401)['code'], 'ADMIN_AUTH_REQUIRED')


class NoAICallTests(CounselingTestCase):
    def test_saving_previewing_submitting_and_reviewing_make_no_ai_calls(self):
        model = FakeModel()
        with patch.object(llm, 'get_model', return_value=model):
            s = self.finished()
            before_draft = len(model.calls)
            draft = self.report(s)  # 기존 '이 내용으로 초안 만들기'는 기존 AI 호출을 쓴다
            self.assertGreater(len(model.calls), before_draft)
            calls, user_id = len(model.calls), self.api('GET', '/me')['id']
            with server.workflow_store.connect() as db:
                before = load_session(db, user_id, s['sessionId'])
            report = self.save_report(s, [{'key': 'events', 'text': '\n'.join(draft['events'])}])
            self.api('GET', '/counseling-centers')
            self.api('GET', '/counseling-centers/daon-mind')
            self.api('GET', '/me/counseling/eligible-conversations')
            application = self.apply(s, report['version'])
            admin = self.counselor('counselor@example.com')
            self.api('GET', '/admin/counseling/applications', client=admin)
            self.api('GET', f"/admin/counseling/applications/{application['id']}", client=admin)
            self.api('PATCH', f"/admin/counseling/applications/{application['id']}/status", {'status': 'REVIEWED'},
                     client=admin)
            self.api('PATCH', '/me/preferences/language', {'appLanguage': 'en'})
            self.api('GET', '/sessions')
            self.assertEqual(len(model.calls), calls)  # 저장·미리보기·제출·확인·언어 저장의 AI 호출은 0회
            with server.workflow_store.connect() as db:
                after = load_session(db, user_id, s['sessionId'])
        self.assertEqual(after, before)  # 대화 이력과 페르소나 상태는 그대로


if __name__ == '__main__':
    import unittest
    unittest.main()
