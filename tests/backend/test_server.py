import io
import json
import logging
import os
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend import server

logging.getLogger('daon.ai').setLevel(logging.ERROR)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'SUPABASE_URL': '', 'SUPABASE_PUBLISHABLE_KEY': '', 'DAON_STORAGE': '', 'VERCEL': '',
                                           'OPENAI_API_KEY': '', 'OPENAI_BASE_URL': '', 'OPENAI_MODEL': '',
                                           'DAON_SESSION_SECRET': ''})
        self.env.start()
        server.DB = str(Path(__file__).parent / ('test-' + uuid.uuid4().hex + '.db'))
        self.client = TestClient(server.app)

    def tearDown(self):
        self.client.close()
        Path(server.DB).unlink(missing_ok=True)
        self.env.stop()

    def test_pages_and_demo_mode_without_key(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/app.js').status_code, 200)
        self.assertEqual(self.client.get('/api/health').json(), {'status': 'ok', 'mode': 'demo', 'relay': ''})
        started = self.client.post('/api/prepare', json={'message': '친구에게 서운한 마음을 전하고 싶어요'})
        self.assertEqual(started.status_code, 200)
        self.assertEqual(started.json()['mode'], 'demo')
        self.assertTrue(started.json()['interview']['message'])
        self.assertEqual(self.client.post('/api/prepare', json={'message': '  '}).status_code, 400)
        self.assertEqual(self.client.post('/api/prepare', json={'message': 'x' * 1001}).status_code, 400)
        self.assertEqual(self.client.post('/api/practice', json={'state': started.json()['state'], 'message': ' '}).status_code, 400)

    def test_frontend_assets_require_cache_revalidation(self):
        for path in ('/', '/index.html', '/app.js?v=report-progress', '/i18n.js?v=report-progress', '/practice.css'):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['cache-control'], 'no-cache')
                cached = self.client.get(path, headers={'If-None-Match': response.headers['etag']})
                self.assertEqual(cached.status_code, 304)
                self.assertEqual(cached.headers['cache-control'], 'no-cache')

    @patch('backend.ai.llm.urlopen', side_effect=AssertionError('Demo must not call an external AI service'))
    @patch('backend.web.missions.urlopen', side_effect=AssertionError('Demo must not call an external service'))
    def test_demo_has_no_external_ai_calls(self, _server, _llm):
        started = self.client.post('/api/prepare', json={'message': '친구와 대화하고 싶어요'})
        self.assertEqual(started.json()['mode'], 'demo')
        summary = self.client.post('/api/summary', json={'state': started.json()['state']})
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(summary.json()['mode'], 'demo')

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

    @patch('backend.web.missions.urlopen')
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
