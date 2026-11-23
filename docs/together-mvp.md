# 다온 AI / TOGETHER MVP

사용자가 제공한 `자연어처리.fig`의 **자연어처리 MVP** 섹션 18개 화면과 Notion 요구사항을 반영했다. 410px 화면, 주황색 액션, 둥근 입력 카드와 말풍선을 사용한다. 최신 DB 설계가 이전 기능·이벤트 문서와 충돌하는 경우 우선한다. 상세 기준과 인수 시나리오는 [구현 기준](implementation-v1.md)에 있다.

OpenAI 모델을 쓰는 AI 파이프라인은 `backend/ai/`에 있다. 안전 분류, 상황 인식 인터뷰, 상황 정리, 상대 역할 대화 연습, 근거 있는 피드백, 상담 전 준비 노트를 `/api/prepare` 등 별도 API로 제공하며, 아직 아래 화면 흐름(`/api/v1`)에는 연결하지 않았다. 구조와 설계에서 바꾼 점은 [다온 AI 구현 설계](daon-ai.md)에 있다.

## 실행

Python 3.11 이상에서 저장소 루트 기준으로 실행한다.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt
python backend/server.py
```

`http://127.0.0.1:8000`에서 회원가입한다. 미리 생성한 계정이나 예시 세션은 없다. `.env.example`은 설정 예시다. 서버는 시작할 때 저장소 루트의 `.env`를 읽으며, 이미 설정된 환경변수가 우선한다. 배포에서는 배포 설정의 환경변수로 지정한다.

피드백의 캐릭터 동작과 항목별 말풍선은 `http://127.0.0.1:8000/feedback-preview.html`에서 로그인 없이 확인할 수 있다.

## 화면과 저장

- 로그인 → 00 나의 대화 → 01 고민 입력 → 02 상황 정리 → 03 요약 → 04 연습 → 05 생각 돌아보기 → 06 피드백 → 완료 목록.
- 이어서 하기와 대화 기록 카드는 현재 단계와 전체 6단계 중 위치를 표시한다. 오른쪽으로 밀거나 삭제를 누르고 확인하면 해당 대화가 삭제된다.
- 새 대화 화면을 열거나 뒤로 가는 것만으로는 세션을 만들지 않는다. 유효한 고민을 제출할 때 생성한다.
- 정상 저장한 답변 3개부터 정리할 수 있다. 이후에도 질문과 답변을 계속할 수 있다.
- 네 요약 항목을 직접 수정할 수 있다. AI 생성 후보, 사용자 확인 요약, 작성 중인 초안을 분리한다. 재생성 후보는 저장한 요약을 자동으로 덮어쓰지 않는다. `저장한 요약 보기`는 생성 없이 복원한다.
- 연습은 발화 없이 마칠 수 있다. 기록이 없으면 빈 화면과 `NO_PRACTICE_DATA` 안내를 표시한다. 없는 대화를 분석하거나 완료 처리하지 않는다. 뒤로 가면 연습을 계속할 수 있다.
- 생각과 전체 스크립트를 보존한다. 완료된 대화를 열면 저장된 06 피드백을 읽으며 완료 상태를 유지한다.
- 요청 중 버튼을 잠그고 실패한 입력을 보존한다. 이미 저장한 답변과 발화는 AI 오류 때문에 삭제하지 않는다. 실패한 생성은 사용자가 명시적으로 다시 요청한다.
- 초안은 입력 후 800ms에 저장하며 이동 전에 다시 확인한다. 실패 후 자동 재시도는 중지한다. 작성 중 변경이 남으면 이탈 경고를 표시하며, 종료 시 저장은 최선의 시도일 뿐 성공을 보장하지 않는다.

로컬 DB는 기본 `backend/together.db`이며 `DAON_DB`로 변경한다. 한 컴퓨터의 같은 DB 안에서도 회원별 소유권을 검사한다. 계정 비밀번호는 PBKDF2-SHA256 해시, 로그인 토큰은 해시만 DB에 저장한다. 브라우저에는 HttpOnly/SameSite 쿠키를 사용한다. 로그아웃 시 로그인 토큰을 무효화하며 세션 기록은 유지한다. 탈퇴 최종 확인 시 해당 회원과 관련 DB 행을 트랜잭션으로 삭제한다. 개발용 비밀번호 정책은 기본 8자 이상이며 이메일 인증은 아직 제공하지 않는다.

콘텐츠 글자 수 제한은 없다. 요청 본문의 기본 기술적 상한은 2 MiB(`DAON_MAX_BODY_BYTES`)이며 초과 시 413을 반환하고 내용을 자르지 않는다. 세션 조회는 수정 시각을 바꾸지 않는다. 수정에는 `expectedVersion`, 생성·제출에는 `Idempotency-Key`를 사용한다. 충돌은 409로 알리고 명시적으로 최신 기록을 다시 열도록 한다. 중단된 AI 요청은 60초 이후 수동 해제할 수 있다.

## AI 어댑터와 평가

기본은 **예시 모드**다. 실제 사람의 감정이나 모델의 평가 결과라고 표시하지 않는다. 실제 AI 연결은 서버에 다음을 설정한다.

```powershell
$env:DAON_AI_URL = 'https://YOUR_ADAPTER/generate'
$env:DAON_AI_TOKEN = 'SERVER_ONLY_TOKEN'
```

어댑터는 HTTPS POST로 `{task, context, instructions}`를 받는다. `context`에는 해당 세션의 고민, 질의응답, 확인 요약, 연습 스크립트·평가 상태, 생각만 포함한다. 회원 프로필·비밀번호·인증 토큰은 포함하지 않는다. 연습 응답은 마지막 저장 요약의 스냅샷을 사용한다.

| task | JSON 응답 필드 |
| --- | --- |
| `question` | `content`: 질문 하나 |
| `summary` | `event`, `feelings`, `unknowns`, `wishes` |
| `reply` | `content`: 다온이 응답 |
| `counselor_report` | `focus`(문자열 또는 null), `events`, `thoughts`, `emotions`, `behaviors`, `unknowns`, `desired_support`(문자열 배열), `additions`(사용자가 선택한 제목·내용 배열) |
| `feedback` | `expression`, `response`, `perspective`, `nextOptions` |

각 필드는 비어 있지 않은 문자열이어야 한다. 연결된 어댑터가 실패하면 502, 문맥 크기 초과를 반환하면 413이며 예시 응답으로 바꾸지 않는다. 외부 모델 사용 시 대화가 해당 어댑터로 전송된다.

**평가 항목·척도·모델·페르소나 반영 규칙이 미정이므로 실제 정량 평가 모델은 연결하지 않았다.** 발화 ID에 연결된 평가 레코드에 `status=not_configured`, `scores=null`을 저장하며 점수를 임의로 만들지 않는다. 피드백 어댑터에는 이러한 평가 상태를 함께 전달한다. 완료한 대화 카드에서 상담 전 리포트를 열 수 있다. 확인한 요약과 선택한 추가 항목만 `counselor_report` 호출로 보내며, AI 미연결 시 확인한 문장을 배치해 초안을 만든다. 복사와 TXT 다운로드는 최종 검토 후 가능하다.

## AI 파이프라인 (`backend/ai/`)

`OPENAI_API_KEY`가 있으면 OpenAI 모델(또는 Codyssey 같은 OpenAI 호환 게이트웨이)로, 없으면 같은 흐름이 규칙 기반 예시 모델로 동작한다. 모든 대화 입력은 먼저 안전 분류를 거친다. 서버는 이 대화를 저장하지 않고, 상태를 HMAC으로 서명한 세션 토큰에 담아 주고받는다. 단계별 규칙과 코드 위치는 [다온 AI 구현 설계](daon-ai.md)에 있다.

**현재 화면 흐름(`/api/v1`)에는 아직 연결하지 않았다.** 화면의 생성 응답은 위 'AI 어댑터와 평가'의 예시 모드 또는 `DAON_AI_URL` 어댑터를 따른다. 파이프라인은 아래 API로 따로 호출할 수 있다. 이전 예시 API(`/api/prepare`, `/api/practice`, `/api/feedback`)는 이 파이프라인으로 대체했다.

| 경로 | 기능 |
| --- | --- |
| `GET /api/health` | 상태, AI 모드(`ai`/`demo`), 중계 게이트웨이 주소 |
| `POST /api/prepare` | 상황 인식 인터뷰 한 턴. 첫 호출이 세션을 시작하며 AI 모드에서는 동의가 필요하다 |
| `POST /api/summary`, `/api/summary/confirm` | 상황 정리 카드 생성·확인과 연습 목표 제안 |
| `POST /api/practice/start`, `/api/practice`, `/api/practice/hint` | 상대 역할 연습 시작·대사·힌트 |
| `POST /api/feedback`, `/api/note` | 근거를 인용한 피드백, 상담 전 준비 노트 |
| `POST /api/support` | 위기 화면의 지원 대화와 다시 시작 |

### 설정

1. `.env.example`을 `.env`로 복사한다. `.env`는 Git에 포함되지 않는다.
2. `OPENAI_API_KEY=` 자리에 API 키를 채운다. 비워 두면 예시 모드다. Codyssey에서 발급받은 키라면 `.env.example`의 [A] 묶음처럼 `OPENAI_BASE_URL=https://copa.codyssey.kr/v1`과 `OPENAI_MODEL`(예: `gpt-5.4-mini`)도 함께 채운다. Codyssey는 OpenAI 호환 Chat Completions만 제공하므로 주소를 보고 그 방식으로 자동 호출한다.
3. 배포하거나 서버를 여러 개 띄울 때는 `DAON_SESSION_SECRET`에 32자 이상의 무작위 문자열을 채운다. 로컬에서 비워 두면 서버를 켤 때마다 임시 키를 쓰므로, 서버를 다시 켜면 진행 중이던 AI 대화를 처음부터 시작해야 한다.
4. 서버를 다시 켜고 `/api/health`가 `"mode": "ai"`를 돌려주는지 확인한다.

Vercel에서는 같은 이름의 환경변수를 넣고 다시 배포한다. Vercel에서 `DAON_SESSION_SECRET`이 없으면 AI 파이프라인 API가 503을 반환한다.

| 변수 | 값 (Codyssey 기준) |
| --- | --- |
| `OPENAI_API_KEY` | Codyssey에서 발급받은 virtual key |
| `OPENAI_BASE_URL` | `https://copa.codyssey.kr/v1` |
| `OPENAI_MODEL` | `gpt-5.4` (Codyssey 모델 표의 OpenAI CHAT 모델) |
| `OPENAI_JSON_MODE`, `OPENAI_TOKEN_PARAM`, `OPENAI_REASONING_EFFORT` | `prompt`, `max_completion_tokens`, `off` (`probe` 확인값. 넣지 않으면 서버가 뜰 때마다 확인 요청을 보냄) |
| `DAON_SESSION_SECRET` | `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`로 새로 만든 값 |
| `OPENAI_SESSION_HEADER` (선택) | `X-Codyssey-Session-Id` |

배포 주소를 아는 사람은 누구나 AI 기능을 써서 Codyssey 토큰을 소모할 수 있다. Hobby 요금제에서는 비밀번호 보호를 쓸 수 없고, Deployment Protection의 Vercel Authentication(All Deployments)은 Vercel 계정으로 프로젝트에 접근 권한이 있는 사람만 들어오게 한다. 주소를 공유하기 전에 보호 방법을 정한다.

## API / DB

새 API는 `/api/v1` 아래에 있다. 모든 회원 데이터는 쿠키 인증과 서버의 소유권 검사를 거친다. 쓰기 요청은 `Content-Type: application/json`, `X-Daon-Request: 1`이 필요하다.

| 경로 | 기능 |
| --- | --- |
| `POST /auth/sign-up`, `/auth/login`, `/auth/logout` | 가입·로그인·로그아웃 |
| `GET/PATCH/DELETE /me`, `POST /me/password` | 계정 관리 |
| `GET/POST /sessions`, `GET /sessions/{id}` | 목록·생성·복원 |
| `PATCH /sessions/{id}/state` | 화면 단계·화이트리스트 초안 저장 |
| `POST .../clarification/questions`, `.../clarification/answers` | 질문과 답변 저장 |
| `POST .../summary/generations`, `PUT .../summary` | 후보 생성·사용자 확인 |
| `POST .../practice/start`, `.../practice/messages`, `.../practice/replies`, `.../practice/finish` | 연습과 명시적 응답 재요청 |
| `PUT .../reflection`, `POST .../feedback/generations`, `.../complete` | 생각·피드백·완료 |
| `GET .../clarification`, `.../summary`, `.../practice/messages`, `.../practice/evaluations`, `.../reflection`, `.../feedback` | 해당 세션 저장 문서 조회 |

테이블은 `accounts`, `auth_tokens`, `conversation_sessions`, `request_keys`다. 세션 JSON 문서 전체를 DB 트랜잭션으로 저장한다. 버전 조건부 UPDATE로 충돌과 중복 처리를 막고, 회원 삭제는 외래키 cascade로 관련 행을 함께 삭제한다. 로컬 JSON 파일은 영구 원본으로 쓰지 않는다.

## Supabase / Vercel 배포 설정

새 v1 회원·세션은 **서버의 private PostgreSQL 스키마**를 사용한다. 기존 익명 미션용 Supabase Auth와 별도 인증이다. 기존 익명 미션 데이터 및 `/api/missions` API는 보존하며 새 계정으로 자동 병합하지 않는다.

1. Supabase의 Connect에서 배포 환경에 맞는 PostgreSQL 연결 문자열을 얻는다. Vercel에서는 transaction pooler를 사용한다.
2. 서버 전용 `DAON_DATABASE_URL`을 설정하고 TLS(`sslmode=require`)를 사용한다. 이 값은 브라우저에 노출하지 않는다.
3. 해당 DB에서 테이블을 소유할 백엔드 역할로 `python -m backend.workflow_store`를 한 번 실행해 `daon_private` 스키마를 준비한다. 기존 public 미션 테이블은 변경하지 않는다. 이 명령은 지정한 DB에 실제 DDL을 실행하므로 배포 대상 DB를 확인하고 실행한다.
4. `DAON_DATABASE_URL`을 Vercel 환경변수로 등록하고 HTTPS 환경에서 검증한다. 배포 환경인데 이 설정이 없으면 503으로 응답하며 임시 SQLite로 전환하지 않는다.

private 스키마를 Data API exposed schemas에 추가하지 않는다. public/anon/authenticated의 스키마·테이블 권한을 철회하고 RLS를 켠다. 소유권은 인증된 백엔드가 각 SQL의 회원 ID 조건으로 검사한다. RLS가 활성화된 private 테이블의 소유자/허용된 서버 역할로 연결해야 한다. 기존 `supabase/migrations/001_missions.sql`은 레거시 익명 미션용이다.

미리보기에는 별도 스키마를 만들고 `DAON_DATABASE_SCHEMA`와 미리보기 역할의 `DAON_DATABASE_URL`을 Vercel Preview에 설정한다. 운영 환경의 기본 스키마는 `daon_private`다. 실제 배포 검증 결과와 남은 운영 설정은 PR에서 확인한다.

Vercel 함수는 서울 Supabase 데이터베이스와 같은 지역인 `icn1`에서 실행하도록 `vercel.json`에 설정한다.

## 검증

```powershell
python -m unittest discover -s backend -v
python scripts/daon_eval.py --demo
npm ci
npm run check
npm test
npm run test:auth
```

브라우저 검증은 설치된 Chrome/Chromium을 사용하며 실행 파일이 자동으로 발견되지 않으면 `CHROME_PATH`를 지정한다. 별도의 Python 실행 파일이 필요하면 `PYTHON`을 지정한다. 테스트는 임시 SQLite와 동적 localhost 포트만 사용하며 실제 운영 계정을 만들지 않는다. 화면 캡처는 무시되는 `.qa/results/`에 저장한다.

AI 테스트(`backend/test_ai.py`)와 `daon_eval.py --demo`는 예시 모델과 가짜 모델을 사용하므로 API 키 없이 돌아가고 외부 호출을 하지 않는다. 실제 모델 점검은 키를 채운 뒤 `python scripts/daon_eval.py`로 실행하며 API 비용이 든다.

### 운영 도메인에서 배포 확인

운영 주소의 `/openapi.json`을 열어 `info.title`이 `Daon API`이고 `POST /api/practice/hint`가 있는지 확인한다. 로그인 기반 대화 기능은 같은 명세의 `DELETE /api/v1/sessions/{session_id}`로 확인할 수 있다.

`GET /api/health`의 `mode`는 새 대화 API의 응답 모드를 나타낸다. 로그인한 사용자가 보는 대화 화면의 응답 모드는 `GET /api/v1/config`의 `data.aiMode`에서 확인한다. 각 값이 `demo`이면 해당 흐름은 예시 응답을 제공한다.
