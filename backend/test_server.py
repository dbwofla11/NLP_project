import io
import json
import os
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend import server


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'SUPABASE_URL': '', 'SUPABASE_PUBLISHABLE_KEY': '', 'DAON_STORAGE': '', 'VERCEL': ''})
        self.env.start()
        server.DB = str(Path(__file__).parent / ('test-' + uuid.uuid4().hex + '.db'))
        self.client = TestClient(server.app)

    def tearDown(self):
        self.client.close()
        Path(server.DB).unlink(missing_ok=True)
        self.env.stop()

    def test_conversation_is_labeled_demo_and_validates(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/app.js').status_code, 200)
        result = self.client.post('/api/prepare', json={'situation': '친구에게 서운함 전하기'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['mode'], 'demo')
        self.assertTrue(all(result.json()[k] for k in ('opening', 'topic', 'followup')))
        self.assertEqual(self.client.post('/api/prepare', json={'situation': '  '}).status_code, 400)
        messages = [{'role': 'user', 'content': 'x' * 1000}]
        reply = self.client.post('/api/practice', json={'situation': '친구', 'messages': messages})
        self.assertEqual(reply.status_code, 200)
        self.assertLessEqual(len(reply.json()['reply']), 1000)
        messages += [{'role': 'assistant', 'content': reply.json()['reply']}, {'role': 'user', 'content': '고마워'}]
        self.assertEqual(self.client.post('/api/feedback', json={'situation': '친구', 'messages': messages}).status_code, 200)
        for invalid in ([], [{'role': 'assistant', 'content': 'hi'}], [{'role': 'system', 'content': 'hi'}], [{'role': 'user', 'content': 'x' * 1001}]):
            self.assertEqual(self.client.post('/api/feedback', json={'situation': '친구', 'messages': invalid}).status_code, 400)
        self.assertEqual(self.client.post('/api/practice', json={'situation':'친구','messages':[{'role':'user','content':'x'}] * 31}).status_code, 400)

    @patch('backend.server.urlopen', side_effect=AssertionError('Demo must not call an external AI service'))
    def test_demo_has_no_external_ai_calls(self, _mock):
        payload = {'situation': '친구와 대화', 'messages': [{'role': 'user', 'content': '안녕'}]}
        self.assertEqual(self.client.post('/api/prepare', json={'situation': payload['situation']}).json()['mode'], 'demo')
        self.assertEqual(self.client.post('/api/practice', json=payload).json()['mode'], 'demo')
        self.assertEqual(self.client.post('/api/feedback', json=payload).json()['mode'], 'demo')

    def test_local_missions_persist_and_invalid_input_does_not_write(self):
        self.assertEqual(self.client.get('/api/config').json()['storage'], 'local')
        self.assertEqual(self.client.post('/api/missions', json={'mission':'','note':'내용'}).status_code, 400)
        self.assertEqual(self.client.post('/api/missions', json={'mission':'인사','note':'  '}).status_code, 400)
        self.assertEqual(self.client.get('/api/missions').json()['missions'], [])
        created = self.client.post('/api/missions', json={'mission':'인사하기','note':'용기를 냈어요'})
        self.assertEqual(created.status_code, 201)
        self.assertEqual(self.client.get('/api/missions').json()['missions'][0], created.json()['mission'])
        mission_id = created.json()['mission']['id']
        self.assertEqual(self.client.delete(f'/api/missions/{mission_id}').status_code, 200)
        self.assertEqual(self.client.get('/api/missions').json()['missions'], [])
        self.assertEqual(self.client.delete(f'/api/missions/{mission_id}').status_code, 404)

    def test_hosted_storage_is_required_and_secrets_are_not_exposed(self):
        with patch.dict(os.environ, {'VERCEL':'1'}):
            self.assertEqual(self.client.get('/api/config').status_code, 503)
            self.assertEqual(self.client.get('/api/missions').status_code, 503)
        with patch.dict(os.environ, {'SUPABASE_URL':'https://demo.supabase.co','SUPABASE_PUBLISHABLE_KEY':'sb_secret_not-public'}):
            response = self.client.get('/api/config')
            self.assertEqual(response.status_code, 503)
            self.assertNotIn('sb_secret', response.text)

    @patch('backend.server.urlopen')
    def test_supabase_forwards_user_token_and_omits_user_id(self, mock_urlopen):
        with patch.dict(os.environ, {'SUPABASE_URL':'https://demo.supabase.co','SUPABASE_PUBLISHABLE_KEY':'sb_publishable_demo'}):
            self.assertEqual(self.client.get('/api/missions').status_code, 401)
            row = {'id':1,'mission':'인사','note':'기록','created_at':'2026-01-01T00:00:00Z'}
            mock_urlopen.return_value.__enter__.return_value = io.BytesIO(json.dumps([row]).encode())
            response = self.client.post('/api/missions', headers={'Authorization':'Bearer user-token'}, json={'mission':'인사','note':'기록'})
            self.assertEqual(response.status_code, 201)
            sent = mock_urlopen.call_args.args[0]
            self.assertEqual(sent.get_header('Authorization'), 'Bearer user-token')
            self.assertNotIn('user_id', json.loads(sent.data))
            mock_urlopen.return_value.__enter__.return_value = io.BytesIO(json.dumps([row]).encode())
            self.assertEqual(self.client.get('/api/missions', headers={'Authorization':'Bearer user-token'}).json()['missions'], [row])
            mock_urlopen.return_value.__enter__.return_value = io.BytesIO(json.dumps([row]).encode())
            self.assertEqual(self.client.delete('/api/missions/1', headers={'Authorization':'Bearer user-token'}).status_code, 200)
            self.assertEqual(mock_urlopen.call_args.args[0].get_method(), 'DELETE')
            self.assertIn('id=eq.1', mock_urlopen.call_args.args[0].full_url)
            self.assertEqual(self.client.delete('/api/missions/1').status_code, 401)


if __name__ == '__main__':
    unittest.main()
