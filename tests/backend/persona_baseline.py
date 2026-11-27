"""Record the AI requests of a fixed conversation: the persona regression check (기능명세 5.1).

The same saved conversation is replayed with fixed AI answers (the rule-based demo model behind a recorder) on the
code before and after a patch. For every step the record keeps what the model was asked (task, system prompt,
model options, the data sent: conversation history and persona settings) and the conversation state that followed
(progress, practice role, difficulty, emotion, turns). Values that change on every run (the prompt security marker,
ids, times) are normalized. tests/backend/test_persona_regression.py compares the patched code with the stored baseline.

Two runs: 'ko' (Korean throughout) and 'en_switch' (the app language changes to English after the first answer).

    # record the baseline from the code before a patch (a separate checkout of that commit)
    python -m tests.backend.persona_baseline --root <checkout of the pre-patch commit> --out tests/backend/fixtures/persona_baseline.json

Regenerate the baseline only when a change to prompts or the AI flow is intended.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import uuid
from pathlib import Path

CONCERN = '팀장님이 회의 일정을 갑자기 바꿔서 준비를 못 했어요.'
ANSWERS = ('회의 한 시간 전에 일정이 바뀌었다는 메시지를 받았어요.', '당황했고 내가 무시당한 것 같아 서운했어요.',
           '다음에는 일정이 바뀌면 미리 알려 주시면 좋겠어요.')
PRACTICE_MESSAGE = '어제 회의 일정이 갑자기 바뀌었을 때 저는 당황했어요. 다음에는 미리 알려 주실 수 있을까요?'
VARIANTS = ('ko', 'en_switch')
ENV = {'OPENAI_API_KEY': '', 'DAON_SESSION_SECRET': '', 'DAON_DATABASE_URL': '', 'SUPABASE_URL': '',
       'SUPABASE_PUBLISHABLE_KEY': '', 'VERCEL': '', 'DAON_STORAGE': '', 'DAON_REGION': ''}
_CANARY = re.compile(r'DAON-GUARD-[0-9A-F]{12}')
_ID = re.compile(r'\b[0-9a-f]{32}\b|\b[0-9a-f]{16}\b')
_TIME = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(\+00:00|Z)?')


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _normal(value):
    if isinstance(value, str):
        return _TIME.sub('<time>', _ID.sub('<id>', _CANARY.sub('<canary>', value)))
    if isinstance(value, list):
        return [_normal(item) for item in value]
    if isinstance(value, dict):
        return {key: _normal(item) for key, item in value.items()}
    return value


def _state(s):
    """The conversation state a step leaves behind (what the screen can show of the persona and progress)."""
    ai = s.get('ai') or {}
    practice = ai.get('practice') or {}
    return _normal({
        'step': s['currentStep'], 'completed': s['completedSteps'], 'answered': s['clarification']['answeredQuestionCount'],
        'clarification': [(m['role'], m.get('kind'), m['content']) for m in s['clarification']['messages']],
        'practice': [(m['role'], m.get('kind'), m['content'], m.get('action', '')) for m in s['practice']['messages']],
        'persona': {key: practice.get(key) for key in ('roleLabel', 'badge', 'scene', 'goal', 'difficulty', 'partner',
                                                       'emotion', 'turnCount', 'maxTurns', 'ended')},
        'setup': (ai.get('setup') or {}).get('goals'),
    })


def run(hooks=None):
    """Replay both variants with the imported backend and return the records.

    hooks(client, stage, session, headers) may call extra endpoints of a patch between steps (stages:
    'switch-language' and 'practice-ready'); any AI call made inside a hook is reported under 'hook_calls'.
    """
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    import logging

    from backend import server
    from backend.ai import llm
    from backend.ai.demo import DemoModel
    logging.getLogger('daon.ai').setLevel(logging.CRITICAL)  # 서버를 불러온 뒤에 줄인다

    class Recorder:
        model = 'fixed-answers'

        def __init__(self):
            self.calls = []

        def generate(self, *, task, system, data, schema, max_output_tokens=4000):
            self.calls.append({'task': task, 'system': _digest(_normal(system)), 'system_length': len(system),
                               'schema': _digest(schema), 'max_output_tokens': max_output_tokens,
                               'data': _normal(json.loads(json.dumps(data, ensure_ascii=False)))})
            return DemoModel().generate(task=task, system=system, data=data, schema=schema)

    records = {}
    previous_db = server.DB
    try:
        for variant in VARIANTS:
            recorder, steps, hook_calls = Recorder(), [], []
            server.DB = str(Path(tempfile.mkdtemp()) / f'persona-{uuid.uuid4().hex}.db')
            headers = {'X-Daon-Request': '1', 'X-Daon-Language': 'ko'}
            with patch.object(llm, 'get_model', return_value=recorder), TestClient(server.app) as client:
                def call(method, path, data=None):
                    response = client.request(method, '/api/v1' + path, headers=headers, json=data)
                    assert response.status_code in (200, 201), response.text
                    return response.json()['data']

                def step(name, method, action, s, data=None):
                    start = len(recorder.calls)
                    s = call(method, f"/sessions/{s['sessionId']}/{action}", {'expectedVersion': s['version'], **(data or {})})
                    steps.append({'step': name, 'calls': recorder.calls[start:], 'state': _state(s)})
                    return s

                def hook(stage, s):
                    if hooks:
                        start = len(recorder.calls)
                        hooks(client, stage, s, headers)
                        hook_calls.extend(recorder.calls[start:])

                call('POST', '/auth/sign-up', {'name': '기준 사용자', 'email': f'{variant}@example.com',
                                               'password': 'password123', 'passwordConfirmation': 'password123'})
                s = call('POST', '/sessions', {'initialConcern': CONCERN})
                s = step('first-question', 'POST', 'clarification/questions', s)
                for index, content in enumerate(ANSWERS):
                    if index == 1 and variant == 'en_switch':
                        headers['X-Daon-Language'] = 'en'  # 상황 정리 도중 앱 언어를 영어로 바꾼다
                        hook('switch-language', s)
                    question = s['clarification']['messages'][-1]
                    s = step(f'answer-{index + 1}', 'POST', 'clarification/answers', s,
                             {'questionId': question['id'], 'content': content})
                    s = step(f'question-{index + 2}', 'POST', 'clarification/questions', s)
                s = step('summary', 'POST', 'summary/generations', s)
                s = step('confirm-summary', 'PUT', 'summary', s, {k: s['summaryCandidate'][k] for k in
                                                                    ('event', 'feelings', 'unknowns', 'wishes')})
                s = step('goals', 'POST', 'practice/start', s)
                s = step('persona', 'POST', 'practice/setup', s, {'goal': s['ai']['setup']['goals'][0], 'difficulty': 'normal'})
                hook('practice-ready', s)  # 연습 도중 다른 화면에 갔다가
                s = call('GET', f"/sessions/{s['sessionId']}")  # 같은 연습을 다시 연다
                steps.append({'step': 'resume', 'calls': [], 'state': _state(s)})
                s = step('practice-message', 'POST', 'practice/messages', s, {'content': PRACTICE_MESSAGE})
            records[variant] = {'steps': steps, 'hook_calls': hook_calls}
            Path(server.DB).unlink(missing_ok=True)
    finally:
        server.DB = previous_db
    return json.loads(json.dumps(records, ensure_ascii=False))  # 저장한 기준과 같은 형태(튜플은 목록)로


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--root', default=str(Path(__file__).resolve().parents[2]),
                        help='checkout whose backend/ runs the scenario (default: this repository)')
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    os.environ.update(ENV)  # 예시 모드, 로컬 임시 DB. 외부 호출은 없다
    sys.path.insert(0, str(Path(args.root).resolve()))
    records = run()
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(records, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f"{args.out}: " + ', '.join(f"{name} {sum(len(s['calls']) for s in record['steps'])}개 호출"
                                      for name, record in records.items()))


if __name__ == '__main__':
    main()
