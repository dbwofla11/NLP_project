import importlib.util
import json
import os
import uuid
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

spec = importlib.util.spec_from_file_location('server', Path(__file__).with_name('server.py'))
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server.DB = str(Path(__file__).parent / ('test-' + uuid.uuid4().hex + '.db'))
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = 'http://127.0.0.1:' + str(cls.httpd.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join()
        Path(server.DB).unlink(missing_ok=True)

    def request(self, path, data=None):
        req = Request(self.base + path, data=None if data is None else json.dumps(data).encode(), headers={'Content-Type': 'application/json'})
        try:
            response = urlopen(req)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.load(response)

    @patch.dict(os.environ, {'OPENAI_API_KEY': ''})
    def test_prepare_practice_feedback_and_validation(self):
        situation = '처음 만난 동기에게 인사'
        status, prep = self.request('/api/prepare', {'situation': situation})
        self.assertEqual(status, 200)
        self.assertEqual(prep['mode'], 'demo')
        self.assertEqual(len({prep[k] for k in ('opening', 'topic', 'followup')}), 3)
        self.assertTrue(all(prep[k] for k in ('opening', 'topic', 'followup')))
        self.assertEqual(self.request('/api/prepare', {'situation': '  '})[0], 400)
        messages = []
        for content in ('안녕하세요', '저는 음악을 좋아해요'):
            messages.append({'role': 'user', 'content': content})
            status, reply = self.request('/api/practice', {'situation': situation, 'messages': messages})
            self.assertEqual((status, reply['mode']), (200, 'demo'))
            self.assertIn(content, reply['reply'])
            messages.append({'role': 'assistant', 'content': reply['reply']})
        status, feedback = self.request('/api/feedback', {'situation': situation, 'messages': messages})
        self.assertEqual((status, feedback['mode']), (200, 'demo'))
        self.assertTrue(all(feedback[k] for k in ('strength', 'suggestion', 'retry')))
        for invalid in ([], [{'role': 'assistant', 'content': 'hi'}], [{'role': 'system', 'content': 'hi'}], [{'role': 'user', 'content': 'x' * 1001}]):
            self.assertEqual(self.request('/api/feedback', {'situation': situation, 'messages': invalid})[0], 400)
        self.assertEqual(self.request('/api/practice', {'situation': situation, 'messages': [{'role': 'user', 'content': 'x'}] * 31})[0], 400)

    @patch.dict(os.environ, {'OPENAI_API_KEY': ''})
    def test_maximum_length_message_can_continue_and_get_feedback(self):
        messages = [{'role': 'user', 'content': '?' * 1000}]
        status, first = self.request('/api/practice', {'situation': '??', 'messages': messages})
        self.assertEqual(status, 200)
        self.assertLessEqual(len(first['reply']), 1000)
        messages.extend([{'role': 'assistant', 'content': first['reply']},
                         {'role': 'user', 'content': '????'}])
        status, second = self.request('/api/practice', {'situation': '??', 'messages': messages})
        self.assertEqual(status, 200)
        messages.append({'role': 'assistant', 'content': second['reply']})
        self.assertEqual(self.request('/api/feedback', {'situation': '??', 'messages': messages})[0], 200)

    def test_missions_persist_and_reject_blanks(self):
        before = self.request('/api/missions')[1]['missions']
        for data in ({'mission': '', 'note': 'note'}, {'mission': 'mission', 'note': '  '}):
            self.assertEqual(self.request('/api/missions', data)[0], 400)
        self.assertEqual(self.request('/api/missions')[1]['missions'], before)
        status, created = self.request('/api/missions', {'mission': '인사하기', 'note': '용기를 냈어요'})
        self.assertEqual(status, 201)
        self.assertEqual(self.request('/api/missions')[1]['missions'][0], created['mission'])
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT note FROM missions WHERE id = ?', (created['mission']['id'],)).fetchone()['note'], '용기를 냈어요')

    @patch.dict(os.environ, {'OPENAI_API_KEY': 'secret-test-key'})
    @patch.object(server.urllib.request, 'urlopen', side_effect=OSError('secret-test-key'))
    def test_provider_failure_falls_back_without_key(self, _):
        result = server.generate('prepare', '인사')
        self.assertEqual(result['mode'], 'demo')
        self.assertNotIn('secret-test-key', json.dumps(result))

    @patch.dict(os.environ, {'OPENAI_API_KEY': 'secret-test-key'})
    @patch.object(server.urllib.request, 'urlopen')
    def test_valid_provider_response_is_labeled_ai(self, mocked):
        import io
        content = json.dumps({'choices': [{'message': {'content': json.dumps({'reply': '반가워요'})}}]}).encode()
        mocked.return_value.__enter__.return_value = io.BytesIO(content)
        self.assertEqual(server.generate('practice', '인사', [{'role': 'user', 'content': '안녕'}]), {'reply': '반가워요', 'mode': 'ai'})


if __name__ == '__main__':
    unittest.main()
