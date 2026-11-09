# TOGETHER MVP

대화가 어려운 상황을 미리 준비하고 가상의 상대와 연습한 뒤 실제 소통 경험을 기록하는 로컬 웹앱입니다.

## 시작하기

Python 3.10 이상이 필요하며 별도 패키지 설치는 필요하지 않습니다. 저장소 루트에서 다음을 실행합니다.

```powershell
python backend/server.py
```

브라우저에서 http://127.0.0.1:8000 을 열고, 종료하려면 서버 창에서 `Ctrl+C`를 누릅니다.

## 기능

- 상황에 맞는 첫마디, 대화 주제와 후속 질문 추천
- 여러 차례 대화 연습 및 잘한 점과 개선 표현 피드백
- 일상 소통 미션 선택과 경험 기록, 다시 조회

기본값은 정해진 예시를 제공하는 데모 모드입니다. 실제 AI를 사용하려면 서버 실행 전에 현재 PowerShell에 API 키를 설정합니다.

```powershell
$env:OPENAI_API_KEY = '발급받은 키'
python backend/server.py
```

`OPENAI_MODEL`로 모델을 바꿀 수 있으며 기본값은 `gpt-4o-mini`입니다. AI 사용 시 입력한 상황과 대화 내용이 OpenAI API로 전달되고 사용료가 발생할 수 있습니다. 키가 없거나 API 호출이 실패하면 데모 응답으로 표시됩니다. 키를 코드나 저장소에 넣지 마세요.

## 구조와 데이터

- `frontend/`: HTML, CSS, 브라우저 JavaScript
- `backend/server.py`: Python HTTP 서버, JSON API, OpenAI 연동 및 SQLite 저장
- `backend/test_server.py`, `tests/`: 서버와 화면 흐름 테스트

미션 기록은 `backend/together.db`에 저장되며 Git에 포함되지 않습니다. 대화 기록은 현재 페이지에서만 유지됩니다. 인증과 사용자별 데이터 분리가 없는 단일 사용자 로컬 MVP입니다. `PORT`와 `TOGETHER_DB` 환경변수로 포트와 DB 경로를 변경할 수 있습니다.

## 테스트

```powershell
python -m unittest discover -s backend -v
node tests/frontend.test.cjs
node --check frontend/app.js
```

실제 OpenAI 응답은 유효한 API 키로 별도 확인해야 합니다. 브라우저의 시각적 배치는 자동 테스트 범위에 포함되지 않습니다.
