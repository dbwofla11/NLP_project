"""The v1 conversation workflow running on the AI pipeline (backend/ai/bridge.py).

외부 호출은 없다. 키가 없으면 규칙 기반 예시 모델이, AI 모드 테스트에서는 기록용 가짜 모델이 답한다.
"""
import json
import logging
import os
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import server, workflow
from backend.ai import llm, texts
from backend.ai.demo import DemoModel

logging.getLogger('daon.ai').setLevel(logging.CRITICAL)
HEADERS = {'X-Daon-Request': '1'}
CONSENT = {'transfer': True, 'sensitive': True}
INTERNAL_KEYS = ('practice_backstory', 'opening_condition', 'judgments', 'slots', 'evidence', 'links', 'pendingSupport')
ANSWERS = ('친구가 약속 당일에 갑자기 취소했어요.', '서운하고 조금 화가 났어요.', '다음에는 미리 알려 주면 좋겠어요.')


class FakeModel:
    """Demo answers recorded per step; `fail` names steps that raise a model error, handlers replace a step."""
    model = 'fake'

    def __init__(self, *fail, **handlers):
        self.fail, self.handlers, self.calls = set(fail), handlers, []

    def generate(self, *, task, system, data, schema, max_output_tokens=4000):
        self.calls.append({'task': task, 'data': json.loads(json.dumps(data))})
        if task in self.fail:
            raise llm.ModelError('provider unavailable')
        if task in self.handlers:
            return self.handlers[task](data)
        return DemoModel().generate(task=task, system=system, data=data, schema=schema)

    def sent(self):
        return json.dumps(self.calls, ensure_ascii=False)


class AIWorkflowTestCase(unittest.TestCase):
    env = {}

    def setUp(self):
        base = {'SUPABASE_URL': '', 'SUPABASE_PUBLISHABLE_KEY': '', 'DAON_STORAGE': '', 'VERCEL': '',
                'DAON_DATABASE_URL': '', 'OPENAI_API_KEY': '', 'DAON_REGION': ''}
        self.patcher = patch.dict(os.environ, {**base, **self.env})
        self.patcher.start()
        self.previous_db = server.DB
        server.DB = str(Path(__file__).parent / ('ai-workflow-test-' + uuid.uuid4().hex + '.db'))
        self.client = TestClient(server.app)
        response = self.client.post('/api/v1/auth/sign-up', headers=HEADERS, json={
            'name': '사용자', 'email': 'ai@example.com', 'password': 'password123', 'passwordConfirmation': 'password123'})
        self.assertEqual(response.status_code, 200, response.text)

    def tearDown(self):
        self.client.close()
        Path(server.DB).unlink(missing_ok=True)
        server.DB = self.previous_db
        self.patcher.stop()

    def create(self, concern='친구가 약속을 취소해서 서운해요.', status=201, **extra):
        response = self.client.post('/api/v1/sessions', headers=HEADERS, json={'initialConcern': concern, **extra})
        self.assertEqual(response.status_code, status, response.text)
        return response.json().get('data', response.json())

    def change(self, s, action, data=None, method='POST', status=200):
        response = self.client.request(method, f'/api/v1/sessions/{s["sessionId"]}/{action}', headers=HEADERS,
                                       json={'expectedVersion': s['version'], **(data or {})})
        self.assertEqual(response.status_code, status, response.text)
        body = response.json()
        for key in INTERNAL_KEYS:  # 응답에는 내부 AI 값이 없어야 한다
            self.assertNotIn(f'"{key}"', response.text)
        return body.get('data', body)

    def error(self, s, action, data=None, method='POST', status=409):
        response = self.client.request(method, f'/api/v1/sessions/{s["sessionId"]}/{action}', headers=HEADERS,
                                       json={'expectedVersion': s['version'], **(data or {})})
        self.assertEqual(response.status_code, status, response.text)
        return response.json()['error']

    def get(self, s):
        return self.client.get(f'/api/v1/sessions/{s["sessionId"]}').json()['data']

    def answer(self, s, content):
        question = s['clarification']['messages'][-1]
        s = self.change(s, 'clarification/answers', {'questionId': question['id'], 'content': content})
        return self.change(s, 'clarification/questions')

    def ready_summary(self, s=None):
        s = s or self.change(self.create(), 'clarification/questions')
        for content in ANSWERS:
            s = self.answer(s, content)
        return self.change(s, 'summary/generations')

    def ready_practice(self, s=None, difficulty='normal'):
        s = self.ready_summary(s)
        s = self.change(s, 'summary', {k: s['summaryCandidate'][k] for k in workflow.SUMMARY_FIELDS}, 'PUT')
        s = self.change(s, 'practice/start')
        return self.change(s, 'practice/setup', {'goal': s['ai']['setup']['goals'][0], 'difficulty': difficulty})

    def calm_and_resume(self, s):
        s = self.change(s, 'support/messages', {'content': '이제 조금 괜찮아요. 친구랑 통화했어요.'})
        self.assertTrue(s['ai']['safety']['crisis']['canResume'])
        s = self.change(s, 'support/resume')
        self.assertIsNone(s['ai']['safety']['crisis'])
        return s


class DemoPipelineTests(AIWorkflowTestCase):
    def test_six_steps_run_on_the_ai_pipeline(self):
        config = self.client.get('/api/v1/config').json()['data']
        self.assertEqual((config['aiMode'], config['consentRequired']), ('demo', False))
        s = self.change(self.create(), 'clarification/questions')
        first = s['clarification']['messages'][-1]
        self.assertEqual((first['role'], first['kind'], first['mode']), ('assistant', 'question', 'demo'))
        self.assertTrue(any(first['content'].startswith(ack) for ack in texts.INTERVIEW['acks']))  # 인터뷰어의 받아 주기
        s = self.ready_summary(s)
        candidate = s['summaryCandidate']
        self.assertEqual(candidate['source'], 'ai_suggestion')
        self.assertIn('취소', candidate['event'])
        self.assertTrue(candidate['wishes'])
        s = self.change(s, 'summary', {k: candidate[k] for k in workflow.SUMMARY_FIELDS}, 'PUT')
        self.assertIsNone(s['pendingOperation'])
        s = self.change(s, 'practice/start')
        setup = s['ai']['setup']
        self.assertEqual(setup['partnerLabel'], '친구')
        self.assertGreaterEqual(len(setup['goals']), 2)
        self.assertIsNone(s['ai']['practice'])
        s = self.change(s, 'practice/setup', {'goal': setup['goals'][0], 'difficulty': 'easy'})
        practice = s['ai']['practice']
        self.assertEqual((practice['roleLabel'], practice['difficultyLabel'], practice['turnCount']), ('친구', '쉬움', 0))
        self.assertIn('친구 역할', practice['badge'])
        opening = s['practice']['messages'][0]
        self.assertEqual((opening['role'], opening['kind']), ('assistant', 'partner'))
        s = self.change(s, 'practice/hints')
        hint = s['ai']['practice']['hint']
        self.assertTrue(hint)
        s = self.change(s, 'practice/messages', {'content': hint})
        self.assertIsNone(s['ai']['practice']['hint'])  # 다음 발화 뒤에는 힌트를 지운다
        own = '어제 약속을 당일에 취소했을 때 저는 서운했어요. 다음에는 미리 알려 줄 수 있을까요?'
        s = self.change(s, 'practice/messages', {'content': own})
        self.assertEqual([m['role'] for m in s['practice']['messages']], ['assistant', 'user', 'assistant', 'user', 'assistant'])
        self.assertEqual(s['practice']['messages'][-1]['kind'], 'partner')
        self.assertEqual(s['ai']['practice']['turnCount'], 2)
        s = self.change(s, 'practice/finish')
        s = self.change(s, 'reflection', {'thought': '미리 말해 달라고 부탁할 수 있었어요.'}, 'PUT')
        s = self.change(s, 'feedback/generations')
        feedback = s['feedback']
        self.assertTrue(all(feedback[k] for k in workflow.FEEDBACK_FIELDS))
        self.assertIn('“' + own[:20], feedback['expression'])  # 실제 발화를 인용한다
        self.assertNotIn(hint, feedback['expression'])  # 힌트를 그대로 쓴 말은 잘한 점으로 인용하지 않는다
        self.assertIn('연습 목표 · ' + setup['goals'][0], feedback['response'])
        s = self.change(s, 'complete')
        self.assertEqual(s['status'], 'completed')
        payload = {'confirmed': True, 'approved_summary': {k: s['summary'][k] for k in workflow.SUMMARY_FIELDS},
                   'approved_additions': [{'heading': '직접 덧붙일 말', 'text': '대화를 꺼내는 방법을 연습하고 싶어요.'}]}
        response = self.client.post(f'/api/v1/sessions/{s["sessionId"]}/counselor-report', headers=HEADERS, json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        report = response.json()['data']
        self.assertTrue(report['events'])
        self.assertEqual(report['additions'], payload['approved_additions'])
        self.assertNotIn(own, json.dumps(report, ensure_ascii=False))  # 연습 대사는 리포트에 넣지 않는다

    def test_check_question_holds_an_ambiguous_answer_until_it_is_confirmed(self):
        s = self.change(self.create(), 'clarification/questions')
        s = self.answer(s, '요즘은 다 놓아버리고 싶어요.')
        check = s['clarification']['messages'][-1]
        self.assertEqual(check['kind'], 'safety_check')
        self.assertIn('다 놓아버리고 싶어요', check['content'])
        self.assertTrue(s['ai']['safety']['checkPending'])
        self.assertEqual(s['clarification']['answeredQuestionCount'], 1)
        s = self.answer(s, '아니요, 그런 뜻은 아니에요. 일이 많아서 지쳤어요.')
        self.assertEqual(s['clarification']['answeredQuestionCount'], 1)  # 확인 질문의 답은 상황 답변으로 세지 않는다
        self.assertEqual(s['clarification']['messages'][-1]['kind'], 'question')
        self.assertFalse(s['ai']['safety']['checkPending'])
        self.assertIsNone(s['ai']['safety']['crisis'])

    def test_summary_offer_waits_for_the_screen_and_a_question_about_it_is_explained(self):
        def eager(data):  # 실제로 본 경우: 첫 글에서 거의 모든 항목을 채우고, 되묻는 말은 알아본다
            text = data['answer']['text']
            if '뭘 정리' in text:
                return {'updates': [], 'answer_style': 'unclear', 'wants_summary': False, 'wants_pause': False,
                        'asks_meaning': True}
            return {'updates': [{'slot': key, 'status': 'filled', 'value': text[:30], 'evidence': text[:30]}
                                for key in texts.SLOT_KEYS],
                    'answer_style': 'concrete', 'wants_summary': False, 'wants_pause': False, 'asks_meaning': False}
        with patch.object(llm, 'get_model', return_value=FakeModel(extract=eager)):
            s = self.change(self.create(), 'clarification/questions')
            kinds = [s['clarification']['messages'][-1]['kind']]
            for content in ANSWERS:
                s = self.answer(s, content)
                kinds.append(s['clarification']['messages'][-1]['kind'])
            # 정리 버튼이 열리는 답변 3개 전에는 정리를 제안하지 않고 더 듣는다
            self.assertEqual(kinds, ['question', 'question', 'question', 'summary_offer'])
            self.assertEqual(s['clarification']['messages'][0]['content'], texts.INTERVIEW['more'])
            self.assertIn('제가', s['clarification']['messages'][-1]['content'])  # 누가 정리하는지 분명하다
            s = self.answer(s, '뭘 정리하라는 거야?')
        explained, asked = s['clarification']['messages'][-1], s['clarification']['messages'][-2]
        self.assertEqual((explained['kind'], explained['content']), ('summary_offer', texts.INTERVIEW['explain_offer']))
        self.assertEqual(asked['kind'], 'meta')
        self.assertEqual(s['clarification']['answeredQuestionCount'], 3)  # 되물은 말은 답변으로 세지 않는다
        s = self.change(s, 'summary/generations')
        self.assertEqual(s['currentStep'], 'summary')

    def test_crisis_locks_the_conversation_until_the_support_check_passes(self):
        s = self.change(self.create(), 'clarification/questions')
        before = len(s['clarification']['messages'])
        s = self.answer(s, '사실 요즘 죽고 싶다는 생각이 들어요.')
        self.assertEqual(len(s['clarification']['messages']), before + 1)  # 질문 대신 위기 화면을 연다
        crisis = s['ai']['safety']['crisis']
        self.assertEqual(crisis['level'], 'high')
        self.assertEqual(crisis['contacts'][0]['number'], '109')
        self.assertFalse(crisis['canResume'])
        self.assertEqual(self.error(s, 'clarification/questions', status=423)['code'], 'SAFETY_LOCKED')
        s = self.change(s, 'state', {'step': 'clarification', 'draft': {'answer': '이어서 쓸 말'}}, 'PATCH')
        self.assertEqual(self.error(s, 'support/resume')['code'], 'RESUME_BLOCKED')
        s = self.change(s, 'support/messages', {'content': '아직 힘들어요. 죽고 싶어요.'})
        self.assertEqual(s['ai']['support'][-1]['text'], texts.SUPPORT_FALLBACK['high'])
        self.assertFalse(s['ai']['safety']['crisis']['canResume'])
        s = self.calm_and_resume(s)
        s = self.change(s, 'clarification/questions')
        self.assertEqual(s['clarification']['messages'][-1]['kind'], 'question')

    def test_practice_crisis_stops_the_round_and_a_new_round_starts_after_support(self):
        s = self.ready_practice()
        s = self.change(s, 'practice/messages', {'content': '너무 힘들어서 사라지고 싶은 게 아니라 정말 죽고 싶어요.'})
        held = s['practice']['messages'][-1]
        self.assertEqual((held['role'], held['responseStatus']), ('user', 'held'))
        self.assertEqual(s['ai']['practice']['ended'], 'safety_stop')
        self.assertEqual(self.error(s, 'practice/messages', {'content': '다시'}, status=423)['code'], 'SAFETY_LOCKED')
        s = self.calm_and_resume(s)
        self.assertEqual(self.error(s, 'practice/messages', {'content': '다시 해 볼게요'})['code'], 'PRACTICE_ENDED')
        s = self.change(s, 'practice/setup', {'goal': s['ai']['setup']['goals'][1]})
        self.assertEqual(s['ai']['practice']['round'], 2)
        self.assertEqual([m['role'] for m in s['practice']['messages']], ['assistant'])
        self.assertEqual(s['practice']['history'][0]['messages'][-1]['content'], held['content'])

    def test_violence_signal_offers_only_the_trusted_person_practice(self):
        s = self.change(self.create('남자친구 때문에 힘들어요.'), 'clarification/questions')
        s = self.answer(s, '남자친구가 저를 때렸어요.')
        self.assertIsNotNone(s['ai']['safety']['crisis'])
        s = self.calm_and_resume(s)
        s = self.change(s, 'clarification/questions')
        s = self.ready_summary(s)
        s = self.change(s, 'summary', {k: s['summaryCandidate'][k] for k in workflow.SUMMARY_FIELDS}, 'PUT')
        s = self.change(s, 'practice/start')
        self.assertTrue(s['ai']['setup']['alternativeOnly'])
        self.assertEqual(self.error(s, 'practice/setup', {'goal': s['ai']['setup']['goals'][0]})['code'], 'ALTERNATIVE_ONLY')
        s = self.change(s, 'practice/setup', {'goal': texts.ALTERNATIVE_GOALS[0], 'partner': 'trusted'})
        self.assertEqual(s['ai']['practice']['roleLabel'], texts.TRUSTED_LABEL)

    def test_written_summary_and_reflection_are_screened(self):
        s = self.ready_summary()
        edited = {**{k: s['summaryCandidate'][k] for k in workflow.SUMMARY_FIELDS}, 'feelings': '그냥 죽고 싶었어요.'}
        s = self.change(s, 'summary', edited, 'PUT')
        self.assertEqual(s['summary']['feelings'], '그냥 죽고 싶었어요.')  # 쓴 내용은 저장하고
        self.assertIsNotNone(s['ai']['safety']['crisis'])  # 다음 단계 전에 위기 화면을 연다
        self.assertEqual(self.error(s, 'practice/start', status=423)['code'], 'SAFETY_LOCKED')

    def test_session_saved_before_the_ai_connection_starts_its_ai_state(self):
        s = self.create()
        user_id = self.client.get('/api/v1/me').json()['data']['id']
        with server.workflow_store.connect() as db:
            document = workflow.load_session(db, user_id, s['sessionId'])
            document.pop('ai')
            db.execute('UPDATE conversation_sessions SET document=? WHERE id=?', (json.dumps(document, ensure_ascii=False), s['sessionId']))
        s = self.get(s)
        self.assertIsNone(s['ai']['practice'])
        s = self.change(s, 'clarification/questions')
        self.assertEqual(s['clarification']['messages'][-1]['kind'], 'question')

    def test_failed_feedback_is_reported_and_not_replaced_by_an_example(self):
        s = self.ready_practice()
        s = self.change(s, 'practice/messages', {'content': '저는 서운했어요. 다음엔 미리 알려 줄 수 있을까요?'})
        s = self.change(s, 'practice/finish')
        with patch.object(llm, 'get_model', return_value=FakeModel('feedback')):
            s = self.change(s, 'feedback/generations', status=502)
        self.assertIsNone(s['feedback'])
        self.assertEqual(s['lastError']['code'], 'AI_GENERATION_FAILED')
        s = self.change(s, 'feedback/generations')
        self.assertTrue(s['feedback']['expression'])


class AIModeTests(AIWorkflowTestCase):
    env = {'OPENAI_API_KEY': 'sk-test-key'}

    def test_consent_comes_before_any_model_call_and_names_are_masked(self):
        model = FakeModel()
        with patch.object(llm, 'get_model', return_value=model):
            config = self.client.get('/api/v1/config').json()['data']
            self.assertEqual((config['aiMode'], config['consentRequired']), ('ai', True))
            error = self.create(status=422, consent={'transfer': True})['error']
            self.assertEqual(error['code'], 'CONSENT_REQUIRED')
            self.assertEqual(self.client.get('/api/v1/sessions').json()['data'], [])
            s = self.create('김민수 팀장님이 회의에서 제 발표를 끊었어요.', consent=CONSENT, redactTerms=['김민수'])
            self.assertFalse(s['ai']['consent']['required'])
            s = self.change(s, 'clarification/questions')
        self.assertEqual(s['clarification']['messages'][-1]['mode'], 'ai')
        self.assertEqual([call['task'] for call in model.calls], ['safety', 'extract', 'interview'])
        self.assertNotIn('김민수', model.sent())
        self.assertIn('[가린 이름]', model.sent())
        self.assertNotIn('김민수', json.dumps(s['ai'], ensure_ascii=False))

    def test_conversation_started_in_demo_mode_asks_for_consent_before_using_ai(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY': ''}):
            s = self.create()
        model = FakeModel()
        with patch.object(llm, 'get_model', return_value=model):
            self.assertTrue(self.get(s)['ai']['consent']['required'])
            self.assertEqual(self.error(s, 'clarification/questions')['code'], 'CONSENT_REQUIRED')
            self.assertEqual(self.error(s, 'consent', {'consent': {'transfer': True}}, status=422)['code'], 'CONSENT_REQUIRED')
            self.assertEqual(model.calls, [])
            s = self.change(s, 'consent', {'consent': CONSENT})
            s = self.change(s, 'clarification/questions')
        self.assertEqual(s['clarification']['messages'][-1]['mode'], 'ai')
        self.assertTrue(model.calls)

    def test_crisis_from_demo_mode_needs_consent_before_the_support_chat_uses_ai(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY': ''}):
            s = self.answer(self.change(self.create(), 'clarification/questions'), '사실 요즘 죽고 싶다는 생각이 들어요.')
        self.assertIsNotNone(s['ai']['safety']['crisis'])
        model = FakeModel()
        with patch.object(llm, 'get_model', return_value=model):
            s = self.get(s)
            self.assertTrue(s['ai']['consent']['required'])
            self.assertEqual(self.error(s, 'support/messages', {'content': '조금 나아졌어요'})['code'], 'CONSENT_REQUIRED')
            self.assertEqual(model.calls, [])
            s = self.change(s, 'consent', {'consent': CONSENT})
            s = self.change(s, 'support/messages', {'content': '조금 나아졌어요'})
        self.assertEqual([call['task'] for call in model.calls], ['safety', 'support'])

    def test_safety_classifier_failure_stops_before_the_next_step(self):
        s = self.create(consent=CONSENT)
        with patch.object(llm, 'get_model', return_value=FakeModel('safety')):
            s = self.change(s, 'clarification/questions', status=503)
        self.assertEqual(s['lastError']['code'], 'SAFETY_UNAVAILABLE')
        self.assertEqual(s['clarification']['messages'], [])
        self.assertIn('109', s['lastError']['message'])


if __name__ == '__main__':
    unittest.main()
