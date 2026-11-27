import json
import os
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

from fastapi import HTTPException
from fastapi.testclient import TestClient
from backend import server
from backend.ai import llm
from backend.ai.demo import DemoModel
from backend.web import workflow

HEADERS = {'X-Daon-Request': '1'}


class RecordingModel:
    """Demo model that remembers what each AI step received, or fails every call."""
    model = 'recording'

    def __init__(self, error=None):
        self.calls, self.error = [], error

    def generate(self, *, task, system, data, schema, max_output_tokens=4000):
        self.calls.append({'task': task, 'data': json.loads(json.dumps(data))})
        if self.error:
            raise self.error
        return DemoModel().generate(task=task, system=system, data=data, schema=schema)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        # OPENAI_API_KEY is cleared so a developer's .env never sends test data to a real model (demo model).
        self.env = patch.dict(os.environ, {'SUPABASE_URL':'','SUPABASE_PUBLISHABLE_KEY':'','DAON_STORAGE':'','VERCEL':'','DAON_DATABASE_URL':'','OPENAI_API_KEY':''})
        self.env.start()
        self.previous_db = server.DB
        server.DB = str(Path(__file__).parent / ('workflow-test-' + uuid.uuid4().hex + '.db'))
        self.client = TestClient(server.app)
        self.signup(self.client, 'one@example.com')

    def tearDown(self):
        self.client.close()
        Path(server.DB).unlink(missing_ok=True)
        server.DB = self.previous_db
        self.env.stop()

    def signup(self, client, email):
        response=client.post('/api/v1/auth/sign-up', headers=HEADERS, json={'name':'사용자','email':email,'password':'password123','passwordConfirmation':'password123'})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()['data']

    def create(self, concern='친구가 약속을 취소해서 서운해요', request_key=None):
        response=self.client.post('/api/v1/sessions',headers={**HEADERS,**({'Idempotency-Key':request_key} if request_key else {})},json={'initialConcern':concern})
        self.assertEqual(response.status_code,201,response.text)
        return response.json()['data']

    def change(self,s,action,data=None,method='POST',status=200,request_key=None):
        response=self.client.request(method,f'/api/v1/sessions/{s["sessionId"]}/{action}',headers={**HEADERS,**({'Idempotency-Key':request_key} if request_key else {})},json={'expectedVersion':s['version'],**(data or {})})
        self.assertEqual(response.status_code,status,response.text)
        return response.json().get('data',response.json())

    def ready_summary(self):
        s=self.create()
        for answer in ('당일에 취소했어요','서운했어요','미리 알려주면 좋겠어요'):
            s=self.change(s,'clarification/questions')
            s=self.change(s,'clarification/answers',{'questionId':s['clarification']['messages'][-1]['id'],'content':answer})
        return self.change(s,'summary/generations')

    def ready_practice(self):
        s=self.ready_summary()
        values={k:s['summaryCandidate'][k] for k in workflow.SUMMARY_FIELDS}
        s=self.change(s,'summary',values,'PUT')
        s=self.change(s,'practice/start')
        # The AI suggests goals for the confirmed summary; the partner role opens the practice.
        return self.change(s,'practice/setup',{'goal':s['ai']['setup']['goals'][0],'difficulty':'normal'})

    def test_report_and_deletion_are_scoped_to_the_owner(self):
        session = self.ready_practice()
        url = '/api/v1/sessions/' + session['sessionId']
        other = TestClient(server.app)
        self.signup(other, 'other-report@example.com')
        payload = {'confirmed': True, 'approved_summary': {k: '' for k in workflow.SUMMARY_FIELDS},
                   'approved_additions': [{'heading':'메모', 'text':'선택한 메모'}]}
        payload['approved_summary']['event'] = '연락했어요 010-1234-5678'
        self.assertEqual(other.post(url + '/counselor-report', headers=HEADERS, json=payload).status_code, 404)
        self.assertEqual(other.request('DELETE', url, headers=HEADERS, json={}).status_code, 404)
        self.assertEqual(self.client.post(url + '/counselor-report', headers=HEADERS, json=payload).status_code, 409)
        session = self.change(session, 'practice/messages', {'content':'연습 전용 문장'})
        session = self.change(session, 'practice/finish')
        session = self.change(session, 'feedback/generations')
        self.change(session, 'complete')
        response = self.client.post(url + '/counselor-report', headers=HEADERS, json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        note = response.json()['data']
        self.assertEqual(note['events'], ['연락했어요 [전화번호 생략]'])
        self.assertEqual(note['desired_support'], [])
        self.assertEqual(note['additions'], payload['approved_additions'])
        self.assertNotIn('연습 전용 문장', str(note))
        model = RecordingModel()
        with patch.object(llm, 'get_model', return_value=model):
            self.assertEqual(self.client.post(url + '/counselor-report', headers=HEADERS, json=payload).status_code, 200)
        self.assertEqual([call['task'] for call in model.calls], ['safety', 'note'])  # 덧붙인 말을 먼저 안전 분류한다
        self.assertNotIn('연습 전용 문장', json.dumps(model.calls, ensure_ascii=False))
        self.assertNotIn('010-1234-5678', json.dumps(model.calls, ensure_ascii=False))
        with patch.object(llm, 'get_model', return_value=RecordingModel(llm.ModelError('down'))):
            self.assertEqual(self.client.post(url + '/counselor-report', headers=HEADERS, json=payload).status_code, 503)
        self.assertEqual(self.client.request('DELETE', url, json={}).status_code, 403)
        self.assertEqual(self.client.request('DELETE', url, headers=HEADERS, json={}).status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get('/api/v1/sessions').json()['data'], [])
        other.close()

    def test_auth_validation_and_no_session_until_submit(self):
        self.assertEqual(self.client.get('/api/v1/sessions').json()['data'],[])
        self.assertEqual(self.client.post('/api/v1/sessions',headers=HEADERS,json={'initialConcern':' \n '}).status_code,422)
        self.assertEqual(self.client.get('/api/v1/sessions').json()['data'],[])
        s=self.create(' 원문\n'+'이야기'*2000+' ')
        self.assertTrue(s['initialConcern'].endswith(' '))
        self.assertGreater(len(s['initialConcern']),5000)
        self.assertIn('HttpOnly',self.client.post('/api/v1/auth/login',headers=HEADERS,json={'email':'one@example.com','password':'password123'}).headers['set-cookie'])
        self.assertEqual(self.client.post('/api/v1/auth/logout',json={}).status_code,403)

    def test_ownership_logout_and_other_account(self):
        s=self.create()
        with TestClient(server.app) as other:
            self.assertEqual(other.get('/api/v1/sessions').status_code,401)
            self.signup(other,'two@example.com')
            self.assertEqual(other.get(f'/api/v1/sessions/{s["sessionId"]}').status_code,404)
            self.assertEqual(other.get('/api/v1/sessions').json()['data'],[])
        self.client.post('/api/v1/auth/logout',headers=HEADERS,json={})
        self.assertEqual(self.client.get('/api/v1/sessions').status_code,401)

    def test_idempotency_and_question_answer_deduplication(self):
        s=self.create(request_key='create-once')
        self.assertEqual(self.create(request_key='create-once')['sessionId'],s['sessionId'])
        self.assertEqual(len(self.client.get('/api/v1/sessions').json()['data']),1)
        s=self.change(s,'clarification/questions')
        before=s
        data={'questionId':s['clarification']['messages'][-1]['id'],'content':'당일 취소'}
        s=self.change(s,'clarification/answers',data,request_key='answer-once')
        replay=self.change(before,'clarification/answers',data,request_key='answer-once')
        self.assertEqual(replay['clarification']['answeredQuestionCount'],1)
        self.change(s,'clarification/answers',data,status=409)
        self.change(s,'summary/generations',status=409)

    def test_draft_restore_version_conflict_and_reads_do_not_touch_timestamp(self):
        s=self.create()
        original=s
        s=self.change(s,'state',{'step':'clarification','draft':{'answer':'작성 중인 답변'}},'PATCH')
        self.change(original,'state',{'step':'clarification','draft':{'answer':'덮어쓰기'}},'PATCH',409)
        restored=self.client.get(f'/api/v1/sessions/{s["sessionId"]}').json()['data']
        self.assertEqual(restored['drafts']['clarification']['answer'],'작성 중인 답변')
        self.assertEqual(restored['updatedAt'],s['updatedAt'])
        self.change(s,'state',{'step':'feedback','draft':{}},'PATCH',409)
        self.change(s,'state',{'step':'clarification','draft':{'userId':'other'}},'PATCH',422)

    def test_summary_preserved_and_new_candidate_requires_confirmation(self):
        s=self.ready_summary()
        self.assertIsNone(s['summary'])
        values=dict.fromkeys(workflow.SUMMARY_FIELDS,'직접 수정한 내용')
        s=self.change(s,'summary',values,'PUT')
        s=self.change(s,'state',{'step':'clarification','draft':{}},'PATCH')
        s=self.change(s,'summary/generations')
        self.assertEqual(s['summary']['event'],'직접 수정한 내용')
        self.assertNotEqual(s['summaryCandidate']['event'],s['summary']['event'])
        self.assertEqual(s['drafts']['summary']['event'],'직접 수정한 내용')
        s=self.change(s,'practice/start')
        self.assertEqual(s['practice']['summarySnapshot']['event'],'직접 수정한 내용')

    def test_zero_turn_finish_opens_report_without_feedback(self):
        practice = self.ready_practice()
        with patch.object(llm, 'get_model') as model:
            finished = self.change(practice, 'practice/finish', request_key='skip-practice')
            replay = self.change(practice, 'practice/finish', request_key='skip-practice')
            model.assert_not_called()
        self.assertEqual(replay, finished)
        self.assertEqual(finished['status'], 'completed')
        self.assertEqual(finished['currentStep'], 'report')
        self.assertEqual(finished['completedSteps'], ['clarification', 'summary', 'practice'])
        self.assertEqual([message['role'] for message in finished['practice']['messages']], ['assistant'])
        self.assertEqual(finished['practice']['utteranceEvaluations'], [])
        self.assertIsNone(finished['feedback'])
        self.change(finished, 'feedback/generations', status=409)

        path = f'/api/v1/sessions/{finished["sessionId"]}'
        approved = {key: finished['summary'][key] for key in workflow.SUMMARY_FIELDS}
        response = self.client.post(path + '/counselor-report', headers=HEADERS,
                                    json={'confirmed': True, 'approved_summary': approved, 'approved_additions': []})
        self.assertEqual(response.status_code, 200, response.text)
        note = response.json()['data']
        self.assertEqual(note['events'], [approved['event']])
        response = self.client.put(path + '/counseling-report', headers=HEADERS,
                                   json={'confirmed': True, 'sections': [{'key': 'events', 'text': note['events'][0]}]})
        self.assertEqual(response.status_code, 200, response.text)
        eligible = self.client.get('/api/v1/me/counseling/eligible-conversations').json()['data']
        self.assertEqual([item['sessionId'] for item in eligible], [finished['sessionId']])

    def test_complete_feedback_and_restore_with_new_login(self):
        s=self.ready_practice()
        s=self.change(s,'practice/messages',{'content':'내 마음도 이해해 줬으면 해'})
        self.assertEqual([m['role'] for m in s['practice']['messages']],['assistant','user','assistant'])
        self.assertEqual(s['practice']['utteranceEvaluations'][0]['scores'],None)
        s=self.change(s,'practice/finish')
        s=self.change(s,'reflection',{'thought':'다른 사정이 있었을 수도 있겠네요'},'PUT')
        s=self.change(s,'feedback/generations')
        self.assertTrue(all(s['feedback'][k] for k in workflow.FEEDBACK_FIELDS))
        s=self.change(s,'complete')
        self.assertEqual(s['status'],'completed')
        with TestClient(server.app) as restored:
            restored.post('/api/v1/auth/login',headers=HEADERS,json={'email':'one@example.com','password':'password123'})
            record=restored.get(f'/api/v1/sessions/{s["sessionId"]}/feedback').json()['data']
            self.assertEqual(record['reflection']['thought'],'다른 사정이 있었을 수도 있겠네요')
            self.assertEqual(record['status'],'completed')
        self.change(s,'state',{'step':'summary','draft':{}},'PATCH',409)

    def test_ai_failure_keeps_saved_answer_and_no_automatic_retry(self):
        s=self.create()
        s=self.change(s,'clarification/questions')
        s=self.change(s,'clarification/answers',{'questionId':s['clarification']['messages'][-1]['id'],'content':'저장할 답변'})
        with patch.object(workflow,'generate',side_effect=HTTPException(502,{'code':'AI_GENERATION_FAILED','message':'생성 실패'})) as provider:
            s=self.change(s,'clarification/questions',status=502)
            self.assertEqual(s['clarification']['answeredQuestionCount'],1)
            self.assertIsNone(s['pendingOperation'])
            self.client.get(f'/api/v1/sessions/{s["sessionId"]}')
            self.assertEqual(provider.call_count,1)

    def test_ai_reply_failure_keeps_utterance_and_manual_retry_does_not_duplicate(self):
        s=self.ready_practice()
        with patch.object(workflow,'generate',side_effect=RuntimeError('provider secret')):
            s=self.change(s,'practice/messages',{'content':'내가 보낸 말'},status=502)
        self.assertEqual(len(s['practice']['messages']),2)
        self.assertEqual(s['practice']['messages'][-1]['content'],'내가 보낸 말')
        self.assertEqual(s['practice']['messages'][-1]['responseStatus'],'failed')
        self.assertNotIn('provider secret',json.dumps(s))
        s=self.change(s,'practice/replies')
        self.assertEqual(len(s['practice']['messages']),3)

    def test_account_deletion_cascades_and_invalidates_all_tokens(self):
        self.ready_practice()
        self.assertEqual(self.client.request('DELETE','/api/v1/me',headers=HEADERS,json={}).status_code,422)
        response=self.client.request('DELETE','/api/v1/me',headers=HEADERS,json={'confirmation':'DELETE'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.client.get('/api/v1/me').status_code,401)
        with server.workflow_store.connect() as db:
            for table in ('accounts','auth_tokens','conversation_sessions','request_keys'):
                self.assertEqual(db.execute(f'SELECT count(*) AS n FROM {table}').fetchone()['n'],0)

    def test_hosted_without_database_fails_closed(self):
        with patch.dict(os.environ,{'VERCEL':'1'}):
            response=self.client.get('/api/v1/sessions')
            self.assertEqual(response.status_code,503)
            self.assertEqual(response.json()['error']['code'],'DATABASE_NOT_CONFIGURED')

    def test_body_limit_is_explicit_and_does_not_create_session(self):
        with patch.dict(os.environ,{'DAON_MAX_BODY_BYTES':'64'}):
            response=self.client.post('/api/v1/sessions',headers=HEADERS,json={'initialConcern':'x'*100})
        self.assertEqual(response.status_code,413)
        self.assertEqual(response.json()['error']['code'],'REQUEST_TOO_LARGE')
        self.assertEqual(self.client.get('/api/v1/sessions').json()['data'],[])

    def test_concurrent_versions_do_not_overwrite_each_other(self):
        s=self.create()
        def write(value):
            return self.client.patch(f'/api/v1/sessions/{s["sessionId"]}/state',headers=HEADERS,json={'expectedVersion':s['version'],'step':'clarification','draft':{'answer':value}}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses=list(pool.map(write,['첫 번째 변경','두 번째 변경']))
        self.assertEqual(sorted(statuses),[200,409])
        restored=self.client.get(f'/api/v1/sessions/{s["sessionId"]}').json()['data']
        self.assertIn(restored['drafts']['clarification']['answer'],['첫 번째 변경','두 번째 변경'])

    def test_model_input_uses_saved_context_and_not_the_profile(self):
        s=self.ready_summary()
        values={k:s['summaryCandidate'][k] for k in workflow.SUMMARY_FIELDS}
        s=self.change(s,'summary',{**values,'event':'저장한 사건 문장'},'PUT')
        model=RecordingModel()
        with patch.object(llm,'get_model',return_value=model):
            s=self.change(s,'practice/start')
            s=self.change(s,'practice/setup',{'goal':s['ai']['setup']['goals'][0]})
            s=self.change(s,'practice/messages',{'content':'내가 바라는 것','userId':'forged-user'})
        self.assertEqual([call['task'] for call in model.calls],['goals','persona','safety','judge','partner'])
        persona=next(call for call in model.calls if call['task']=='persona')
        self.assertEqual(persona['data']['user_story'],['저장한 사건 문장'])  # 연습은 확인한 요약 스냅샷을 쓴다
        sent=json.dumps(model.calls,ensure_ascii=False)
        self.assertNotIn('one@example.com',sent)
        self.assertNotIn('forged-user',sent)
        self.assertEqual(s['practice']['messages'][-1]['mode'],'demo')
        self.assertNotIn('practice_backstory',json.dumps(s,ensure_ascii=False))  # 연습용 속사정은 화면에 보내지 않는다

    def test_model_failure_preserves_utterance_and_reports_the_error(self):
        s=self.ready_practice()
        with patch.object(llm,'get_model',return_value=RecordingModel(llm.ModelError('provider down'))):
            s=self.change(s,'practice/messages',{'content':'보존할 발화'},status=503)
        self.assertEqual(s['practice']['messages'][-1]['content'],'보존할 발화')
        self.assertEqual(s['practice']['messages'][-1]['responseStatus'],'failed')
        self.assertEqual(s['lastError']['code'],'SAFETY_UNAVAILABLE')  # 안전 분류 없이 다음 단계로 넘어가지 않는다
        self.assertNotIn('provider down',json.dumps(s,ensure_ascii=False))

    def test_deleted_account_is_not_recreated_by_inflight_ai(self):
        s=self.create()
        account=self.client.get('/api/v1/me').json()['data']
        def delete_during_generation(_task,_session):
            with server.workflow_store.connect() as db:
                db.execute('DELETE FROM accounts WHERE id=?',(account['id'],))
            return {'content':'늦게 도착한 질문','mode':'ai'}
        with patch.object(workflow,'generate',side_effect=delete_during_generation):
            self.change(s,'clarification/questions',status=404)
        with server.workflow_store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) AS n FROM conversation_sessions').fetchone()['n'],0)


if __name__=='__main__':
    unittest.main()
