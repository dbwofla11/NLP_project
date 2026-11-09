# 다온 AI 시연 MVP

친구에게 서운함을 전달하거나 부탁을 거절하는 상황에서 표현을 연습하고, 일상 미션을 기록하는 웹앱입니다. **현재 캐릭터 대화와 피드백은 미리 작성된 예시입니다.** 외부 AI API나 감정 평가 모델은 호출하지 않습니다.

## 로컬 실행

Python 3.11 이상이 필요합니다. 저장소 루트에서:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt
python backend/server.py
```

브라우저에서 `http://127.0.0.1:8000`을 엽니다. 서버는 `Ctrl+C`로 종료합니다. 로컬 모드의 미션은 `backend/together.db`에 저장되며 Git에 포함되지 않습니다. 로컬 DB는 컴퓨터의 공용 단일 사용자 저장소입니다. 대화 기록은 새로고침하면 사라집니다.

## 구성

- `frontend/`: HTML, CSS, JavaScript 화면
- `backend/server.py`: FastAPI, 예시 대화 및 미션 API
- `supabase/migrations/001_missions.sql`: 사용자별 기록과 RLS 정책
- `tests/`, `backend/test_server.py`: 화면 흐름 및 API 테스트

발표자료의 Next.js, 감정 평가 모델, AI 대화 API는 아직 사용하지 않습니다. 현재 화면은 일반 브라우저 JavaScript이며 FastAPI가 정적 파일도 제공합니다.

## Vercel + Supabase 배포 준비

배포 전 Supabase 프로젝트와 Vercel 프로젝트가 필요합니다. 아직 실제 서비스에 연결하거나 배포하지 않았습니다.

1. Supabase 프로젝트를 만들고 Auth 설정에서 **Anonymous Sign-Ins**를 켭니다. 악용 방지 설정은 서비스 공개 범위에 맞게 구성합니다.
2. `supabase/migrations/001_missions.sql`을 Supabase SQL Editor에서 실행합니다. `missions` 테이블의 RLS가 켜지고 로그인한 익명 사용자 자신의 기록만 읽고 만들고 삭제할 수 있도록 정책이 설정됩니다.
3. Vercel에서 GitHub 저장소를 가져옵니다. 프로젝트 루트의 FastAPI 엔트리포인트는 `pyproject.toml`에 지정되어 있습니다. `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `DAON_STORAGE=supabase` 환경변수를 설정합니다. Supabase의 **publishable 키 또는 레거시 anon 키**를 사용하고 secret/service-role 키는 넣지 마세요.
4. Preview 배포에서 `/api/health`, `/api/config`와 화면 전체를 확인합니다. 서로 다른 브라우저 두 개로 각각 미션을 저장하고 서로의 기록을 조회하거나 삭제할 수 없는지 검증한 후 공개합니다.

Vercel 환경이거나 `DAON_STORAGE=supabase`인 상태에서 Supabase 설정이 빠지면 기록 API는 오류를 반환합니다. SQLite로 조용히 전환하지 않습니다. 사용자 세션은 브라우저에 저장되며, 브라우저 데이터를 지우거나 다른 기기를 사용하면 기존 익명 기록에 다시 접근할 수 없습니다. 공유 기기에서는 주의가 필요합니다. 운영 전 실제 데이터 보관 기간, 삭제 절차, 개인정보 안내와 익명 가입 악용 방지 설정도 정해야 합니다.

## 테스트

```powershell
python -m unittest discover -s backend -v
node tests/frontend.test.cjs
node tests/auth.test.cjs
node --check frontend/app.js
```

Supabase 접근 테스트는 모의 응답을 사용합니다. 실제 Supabase 프로젝트의 RLS, Vercel 배포, 브라우저 시각 검증은 별도로 확인해야 합니다.
