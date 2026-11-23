# 다온 AI 시연 MVP

상담 전에 자기 상황을 정리하고 어려운 대화를 미리 연습하는 웹앱입니다. 다온이 한 번에 하나씩 물어 상황을 정리하고, 상황 속 상대 역할로 대화 연습을 한 뒤 근거 있는 피드백과 상담 전 준비 노트를 만듭니다. 모든 입력은 먼저 안전 분류를 거칩니다. 일상 미션 기록도 함께 제공합니다.

`OPENAI_API_KEY`가 있으면 OpenAI 모델(기본 `gpt-6.1-terra`)로 동작하고, 없으면 같은 흐름이 미리 정해 둔 예시 응답으로 동작합니다(시연 모드). AI 구조와 설계에서 바꾼 점은 [다온 AI 구현 설계](daon-ai.md)를 참고하세요.

## 로컬 실행

Python 3.11 이상이 필요합니다. 저장소 루트에서:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt
python backend/server.py
```

브라우저에서 `http://127.0.0.1:8000`을 엽니다. 서버는 `Ctrl+C`로 종료합니다. 로컬 모드의 미션은 `backend/together.db`에 저장되며 Git에 포함되지 않습니다. 로컬 DB는 컴퓨터의 공용 단일 사용자 저장소입니다. 대화 기록은 서버에 저장하지 않으며 새로고침하면 사라집니다.

### AI 연결

1. `.env.example`을 `.env`로 복사합니다. `.env`는 Git에 포함되지 않습니다.
2. `OPENAI_API_KEY=` 자리에 API 키를 채웁니다. 비워 두면 시연 모드로 동작합니다. Codyssey에서 발급받은 키라면 `.env.example`의 [A] 묶음처럼 `OPENAI_BASE_URL=https://copa.codyssey.kr/v1`과 `OPENAI_MODEL`(예: `gpt-5.4-mini`)도 함께 채웁니다. Codyssey는 OpenAI 호환 Chat Completions만 제공하므로 주소를 보고 그 방식으로 자동 호출합니다.
3. 배포하거나 서버를 여러 개 띄울 때는 `DAON_SESSION_SECRET`에 32자 이상의 무작위 문자열을 채웁니다. 로컬에서 비워 두면 서버를 켤 때마다 임시 키를 쓰므로, 서버를 다시 켜면 진행 중이던 대화를 처음부터 시작해야 합니다.
4. 서버를 다시 켜고 화면 위쪽 안내가 'AI 대화 연습'으로 바뀌었는지 확인합니다. AI 모드에서는 시작 화면에서 국외 전송 확인과 민감정보 처리 동의를 따로 받습니다.

모델은 `OPENAI_MODEL`로 바꿀 수 있습니다. 나머지 설정은 `.env.example`의 설명을 참고하세요.

## 구성

- `frontend/`: HTML, CSS, JavaScript 화면
- `backend/server.py`: FastAPI, 미션 API, AI 라우터 연결과 정적 파일 제공
- `backend/ai/`: 안전 분류, 상황 인식·정리, 대화 연습, 피드백, 준비 노트 파이프라인과 프롬프트
- `supabase/migrations/001_missions.sql`: 사용자별 기록과 RLS 정책
- `tests/`, `backend/test_server.py`, `backend/test_ai.py`: 화면 흐름, API, AI 파이프라인 테스트
- `scripts/daon_eval.py`: 실제 모델로 돌리는 정기 점검(안전 분류, 인젝션 문장, 가상 사용자)

현재 화면은 일반 브라우저 JavaScript이며 FastAPI가 정적 파일도 제공합니다. 감정 평가 모델은 따로 두지 않고, 상대의 감정 상태는 LLM 턴 판단과 서버 규칙으로 정합니다.

## Vercel + Supabase 배포 준비

배포 전 Supabase 프로젝트와 Vercel 프로젝트가 필요합니다. 아직 실제 서비스에 연결하거나 배포하지 않았습니다.

1. Supabase 프로젝트를 만들고 Auth 설정에서 **Anonymous Sign-Ins**를 켭니다. 악용 방지 설정은 서비스 공개 범위에 맞게 구성합니다.
2. `supabase/migrations/001_missions.sql`을 Supabase SQL Editor에서 실행합니다. `missions` 테이블의 RLS가 켜지고 로그인한 익명 사용자 자신의 기록만 읽고 만들고 삭제할 수 있도록 정책이 설정됩니다.
3. Vercel에서 GitHub 저장소를 가져옵니다. 프로젝트 루트의 FastAPI 엔트리포인트는 `pyproject.toml`에 지정되어 있습니다. `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `DAON_STORAGE=supabase` 환경변수를 설정합니다. Supabase의 **publishable 키 또는 레거시 anon 키**를 사용하고 secret/service-role 키는 넣지 마세요.
4. 같은 화면에서 AI 환경변수를 넣습니다. Vercel에서 `DAON_SESSION_SECRET`이 없으면 대화 API가 오류를 반환합니다. 환경변수를 바꾼 뒤에는 다시 배포해야 반영됩니다.

   | 변수 | 값 (Codyssey 기준) |
   |---|---|
   | `OPENAI_API_KEY` | Codyssey에서 발급받은 virtual key |
   | `OPENAI_BASE_URL` | `https://copa.codyssey.kr/v1` |
   | `OPENAI_MODEL` | `gpt-5.4` (Codyssey 모델 표의 OpenAI CHAT 모델) |
   | `OPENAI_JSON_MODE`, `OPENAI_TOKEN_PARAM`, `OPENAI_REASONING_EFFORT` | `prompt`, `max_completion_tokens`, `off` (`probe` 확인값. 넣지 않으면 서버가 뜰 때마다 확인 요청을 보냄) |
   | `DAON_SESSION_SECRET` | `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`로 새로 만든 값 |
   | `OPENAI_SESSION_HEADER` (선택) | `X-Codyssey-Session-Id` |

5. 배포 뒤 **Settings > Functions > Function Regions**에서 서울(`icn1`)을 고르고 다시 배포합니다. 기본값은 미국 동부(`iad1`)인데, 연습 한 턴마다 Codyssey를 세 번 부르므로 서울이 더 빠르고 대화 처리도 국내에서 이뤄집니다.
6. Preview 배포에서 `/api/health`(`"mode": "ai"`, `"relay": "copa.codyssey.kr"`), `/api/config`와 화면 전체를 확인합니다. 서로 다른 브라우저 두 개로 각각 미션을 저장하고 서로의 기록을 조회하거나 삭제할 수 없는지 검증한 후 공개합니다.

배포 주소를 아는 사람은 누구나 AI 기능을 써서 Codyssey 토큰을 소모할 수 있습니다. Hobby 요금제에서는 비밀번호 보호를 쓸 수 없고, Deployment Protection의 Vercel Authentication(All Deployments)은 Vercel 계정으로 프로젝트에 접근 권한이 있는 사람만 들어오게 합니다. 주소를 공유하기 전에 보호 방법을 정하세요.

Vercel 환경이거나 `DAON_STORAGE=supabase`인 상태에서 Supabase 설정이 빠지면 기록 API는 오류를 반환합니다. SQLite로 조용히 전환하지 않습니다. 사용자 세션은 브라우저에 저장되며, 브라우저 데이터를 지우거나 다른 기기를 사용하면 기존 익명 기록에 다시 접근할 수 없습니다. 공유 기기에서는 주의가 필요합니다. 운영 전 실제 데이터 보관 기간, 삭제 절차, 개인정보 안내와 익명 가입 악용 방지 설정도 정해야 합니다.

## 테스트

```powershell
python -m unittest discover -s backend -v
node tests/frontend.test.cjs
node tests/auth.test.cjs
node --check frontend/app.js
python scripts/daon_eval.py --demo
```

AI 테스트는 예시 모델과 가짜 모델을 사용하므로 API 키 없이 돌아가고 외부 호출을 하지 않습니다. 실제 모델 점검은 키를 채운 뒤 `python scripts/daon_eval.py`로 실행하며 API 비용이 듭니다. Supabase 접근 테스트는 모의 응답을 사용합니다. 실제 Supabase 프로젝트의 RLS, Vercel 배포, 브라우저 시각 검증은 별도로 확인해야 합니다.
