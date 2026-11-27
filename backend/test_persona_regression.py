"""기존 페르소나 충돌 테스트(기능명세 5.1): 새 사용자 기능이 AI 요청과 대화·페르소나 상태를 바꾸지 않는지 본다.

backend/fixtures/persona_baseline.json은 패치 전 코드(origin/master c6368c1)로 같은 대화를 고정 AI 응답으로 재현해
기록한 것이다(scripts/persona_baseline.py). 여기서는 지금 코드로 같은 대화를 재현하되, 상황 정리 도중 계정 언어를
영어로 저장하고, 연습 도중 마이페이지·상담 신청 화면이 부르는 경로를 거친 뒤 같은 연습을 다시 연다. 시스템 프롬프트,
모델 옵션, 보낸 데이터(대화 이력·페르소나 설정)와 단계별 상태가 기준과 같아야 하고, 끼워 넣은 조작의 AI 호출은 0회다.
"""
import importlib.util
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location('persona_baseline', ROOT / 'scripts' / 'persona_baseline.py')
baseline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(baseline)


def patch_actions(client, stage, s, headers):
    """What the patched screens do between conversation steps. None of it may reach the model."""
    def call(method, path, data=None, status=200):
        response = client.request(method, '/api/v1' + path, headers=headers, json=data)
        assert response.status_code == status, response.text
        return response.json()
    if stage == 'switch-language':  # 마이페이지 언어 설정에서 English 저장
        assert call('PATCH', '/me/preferences/language', {'appLanguage': 'en'})['data'] == {'appLanguage': 'en'}
        assert call('GET', '/me')['data']['appLanguage'] == 'en'
    elif stage == 'practice-ready':  # 연습 도중 마이페이지, 상담 신청 탭(센터 목록·상세·제출 가능한 대화)을 오간다
        call('GET', '/me')
        call('GET', '/sessions')
        centers = call('GET', '/counseling-centers')['data']
        call('GET', f"/counseling-centers/{centers[0]['id']}")
        assert call('GET', '/me/counseling/eligible-conversations')['data'] == []  # 진행 중인 대화는 낼 수 없다
        call('GET', f"/sessions/{s['sessionId']}/counseling-report", status=404)


class PersonaRegressionTests(unittest.TestCase):
    def test_patched_screens_keep_the_ai_requests_and_persona_state_of_the_pre_patch_code(self):
        expected = json.loads((ROOT / 'backend' / 'fixtures' / 'persona_baseline.json').read_text(encoding='utf-8'))
        with patch.dict(os.environ, baseline.ENV):
            actual = baseline.run(hooks=patch_actions)
        self.assertEqual(sorted(actual), sorted(expected))
        for variant in expected:
            self.assertEqual(actual[variant]['hook_calls'], [], f'{variant}: the patched screens called the model')
            for before, after in zip(expected[variant]['steps'], actual[variant]['steps'], strict=True):
                with self.subTest(variant=variant, step=before['step']):
                    self.assertEqual(after['step'], before['step'])
                    self.assertEqual(after['calls'], before['calls'])  # 프롬프트·모델 옵션·보낸 데이터
                    self.assertEqual(after['state'], before['state'])  # 진행 단계·답변·상대 역할·난이도·감정·횟수
        tasks = [call['task'] for step in actual['en_switch']['steps'] for call in step['calls']]
        self.assertIn('partner', tasks)  # 연습 대사까지 비교했다


if __name__ == '__main__':
    unittest.main()
