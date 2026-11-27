# 다온 AI / TOGETHER MVP

사용자가 제공한 `자연어처리.fig`의 **자연어처리 MVP** 섹션 18개 화면과 Notion 요구사항을 반영했다. 410px 화면, 주황색 액션, 둥근 입력 카드와 말풍선을 사용한다. 최신 DB 설계가 이전 기능·이벤트 문서와 충돌하는 경우 우선한다. 상세 기준과 인수 시나리오는 [구현 기준](implementation-v1.md)에 있다.

화면의 질문, 요약 후보, 연습 상대, 피드백, 상담 전 리포트는 `backend/ai/`의 AI 파이프라인(안전 분류, 상황 인식 인터뷰, 상황 정리, 연습 목표와 상대 역할, 근거 있는 피드백, 상담 전 준비 노트)이 만든다. 모든 입력은 먼저 안전 분류를 거친다. 구조와 설계에서 바꾼 점은 [다온 AI 구현 설계](daon-ai.md)에 있다.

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

## 백엔드 구조

- `backend/server.py`는 FastAPI 앱을 시작하고 일반 API, AI API, 프론트엔드 파일을 연결한다.
- `backend/web/`은 로그인과 계정 설정(`auth.py`), SQLite·PostgreSQL 저장소(`store.py`), 대화 진행과 저장(`workflow.py`), 상담 신청과 상담사 화면(`counseling.py`), 기존 미션 API(`missions.py`)를 맡는다.
- `backend/ai/`는 모델 호출(`llm.py`)과 화면 연결(`bridge.py`)을 맡는다. 각 단계의 로직과 프롬프트는 `backend/ai/stages/<단계>/flow.py`와 `prompts.py`에서 함께 찾을 수 있다. 연습 상대의 페르소나는 `stages/practice/`에 있다.
- `backend/utils/`에는 요청 검증, 다국어 메시지, 개인정보 가리기, 환경 설정 로딩 등 공용 코드가 있다.
- `tests/backend/`에는 Python 테스트, 페르소나 회귀 기준 JSON, AI 평가 도구가 있다. 브라우저 테스트는 `tests/`에 있다.

## 화면과 저장

- 로그인 → 00 나의 대화 → 01 고민 입력 → 02 상황 정리 → 03 요약 → 04 연습 → 05 생각 돌아보기 → 06 피드백 → 상담 전 리포트.
- 하단 메뉴는 `나의 대화 · 상담 신청 · 마이페이지` 세 개다(Figma '교수님 피드백' 목업, 2026-11-27).
- **상담 전 리포트 작성 완료와 상담 신청**: 상담 전 리포트에서 한국어 본문을 검토하고 `리포트 작성 완료`를 누르면 저장할 때마다 버전이 올라가는 리포트가 된다(기존 초안 생성·직접 수정·복사·TXT 내려받기는 그대로). 리포트를 저장했고 신청 이력이 없는 완료 대화의 카드에만 `상담 신청하기`가 보이고, 누르면 그 대화를 미리 고른 채 상담센터 목록을 연다. 하단 `상담 신청` 탭으로 들어오면 대화를 직접 고른다. 센터 상세에서 `상담 신청하기` → 제출할 대화 선택·한국어 미리보기·상담 희망 언어 선택 → 확인 창(`돌아가기`는 선택 유지) → 제출 완료. 홈 카드에는 `상담 신청 완료`, 센터명, 신청일이 보이고 신청 버튼은 사라진다. 서버는 제출 때 대화 소유권, 리포트 버전(미리 본 뒤 바뀌면 `409 REPORT_CHANGED`), 센터 접수 여부를 다시 확인하고, 두 번 누르거나 응답이 끊겨 같은 키로 다시 보내도 신청은 한 건만 저장한다. 신청에는 제출 당시 리포트 사본이 남아, 나중에 리포트를 고쳐도 상담사는 제출본을 본다.
- **상담사(상담센터 관리자) 화면**: 로그인 화면 아래 `상담사이신가요? 상담사 로그인`(또는 `/#admin`)에서 상담사 계정으로 로그인한다. 소속 센터의 신청만 보이고 `전체 / 새 신청 / 확인 완료`로 거른다. 신청 상세에는 신청자 표시명, 희망 언어, 신청일과 제출 당시의 한국어 리포트가 보이고, `확인 완료로 표시`하면 확인자와 최초 확인 시각을 저장한다. 상담사 계정은 아래 '상담사 계정'의 명령으로만 발급한다.
- 상담센터는 검토용 예시 두 곳(`daon-mind` 다온 마음상담센터, `together` 함께 상담센터, `backend/web/counseling.py`)이다. `DAON_CLOSED_CENTERS=together`처럼 쉼표로 적은 센터는 접수를 중단한다(목록에서 빠지고 상세의 신청 버튼이 꺼진다).
- 화면 언어는 한국어와 영어 두 가지다. 첫 화면(로그인·회원가입) 오른쪽 위의 지구본 버튼을 누르면 `한국어`·`English`가 나오고, 고르면 바로 바뀐다. 로그인한 뒤에는 마이페이지의 `언어 설정`에서 바꾼다. 누르면 계정에 저장하고(`appLanguage`) 바로 바뀌며 `언어를 바꿨어요` 확인 카드를 보여 준다. 저장에 실패하면 지금 언어를 그대로 쓰고 고른 값을 남겨 `다시 저장하기`로 재시도한다. 다시 로그인하거나 다른 기기에서 로그인해도 계정에 저장된 언어를 적용한다. 로그인 전에는 그 기기(브라우저)에 저장되고, 영어 화면에서 가입하면 계정의 언어도 영어가 된다. 다온의 질문·연습 상대·피드백·안내와 오류 문구도 그 언어로 나온다. 상담 전 리포트는 영어로 쓴 경우 영어 초안을 확인한 뒤 상담사에게 보낼 한국어본을 만들어 다시 확인하고, 한국어로 내보낸다.
- 이어서 하기와 대화 기록 카드는 현재 단계와 전체 6단계 중 위치를 표시한다. 상담 전 리포트가 저장된 기록은 진척도 6칸을 모두 표시한다. 오른쪽으로 밀거나 삭제를 누르고 확인하면 해당 대화가 삭제된다.
- 새 대화 화면을 열거나 뒤로 가는 것만으로는 세션을 만들지 않는다. 유효한 고민을 제출할 때 생성한다.
- AI 모드에서는 새 대화를 시작할 때 국외 전송 확인과 민감정보 처리 동의를 따로 받고, 실명·회사명을 가릴 이름으로 적을 수 있다. 동의 전에는 아무것도 모델로 보내지 않는다. 예시 모드에서 시작한 대화를 AI 모드에서 이어 가면 그 화면에서 동의를 받는다.
- 상황 정리 질문은 다온이 앞선 답을 보고 한 번에 하나씩 만든다. 뜻이 모호한 위험 표현에는 `다온 · 확인` 질문을 먼저 보여 주며, 그 답은 상황 답변 수에 세지 않는다.
- 정상 저장한 답변 3개부터 정리할 수 있다. 이후에도 질문과 답변을 계속할 수 있다.
- 위험 신호가 분류되면 대화 단계 대신 위기 안내(연락처 전화 연결)와 지원 대화를 보여 주고, 다른 단계 요청은 423으로 막는다. 지원 대화의 마지막 말이 다시 확인을 통과해야 `다시 시작하기`가 열린다. 요약에 직접 고쳐 쓴 내용, 생각 돌아보기, 리포트에 덧붙인 말도 다음 단계 전에 안전 분류를 거친다.
- 네 요약 항목을 직접 수정할 수 있다. AI 생성 후보, 사용자 확인 요약, 작성 중인 초안을 분리한다. 재생성 후보는 저장한 요약을 자동으로 덮어쓰지 않는다. `저장한 요약 보기`는 생성 없이 복원한다.
- 연습 전에 확인한 요약으로 AI가 제안한 연습 목표(직접 쓰기 가능)와 상대 난이도를 고른다. 다온이 상대 역할(예: 친구)로 첫 대사를 하고, 상대 감정 상태·남은 횟수(20회)·힌트를 보여 준다. 폭력·학대 신호가 있었으면 원래 상대 대신 믿을 만한 사람에게 털어놓는 연습만 연다. 목표 도달·횟수 제한·안전 확인으로 끝난 연습은 새 회차로 다시 할 수 있고, 이전 회차 기록은 `practice.history`에 보관한다.
- 사용자 발화가 0건이면 `연습 마치기`에서 확인한 상황 요약을 바탕으로 상담 전 리포트 작성 화면을 바로 연다. 이 기록의 카드에는 `6/6 · 대화를 하지않음`을 표시하고 진척도 6칸을 모두 채운다. 발화가 있으면 돌아보기와 피드백을 거친 뒤 `상담 전 리포트 작성`으로 이어진다.
- 피드백 네 말풍선에는 실제 발화를 인용한 잘한 점(내 표현), 목표 결과와 전환점(상대 반응), 아쉬운 점과 이유(다른 관점), 대안 문장과 다음 단계(다음 대화)를 담는다.
- 생각과 전체 스크립트를 보존한다. 피드백이 있는 완료 대화에서는 저장된 피드백을 다시 볼 수 있다. 발화 없이 완료한 대화에서는 상담 전 리포트를 다시 열 수 있다.
- 요청 중 버튼을 잠그고 실패한 입력을 보존한다. 이미 저장한 답변과 발화는 AI 오류 때문에 삭제하지 않는다. 실패한 생성은 사용자가 명시적으로 다시 요청한다.
- 초안은 입력 후 800ms에 저장하며 이동 전에 다시 확인한다. 실패 후 자동 재시도는 중지한다. 작성 중 변경이 남으면 이탈 경고를 표시하며, 종료 시 저장은 최선의 시도일 뿐 성공을 보장하지 않는다.

로컬 DB는 기본 `backend/together.db`이며 `DAON_DB`로 변경한다. 한 컴퓨터의 같은 DB 안에서도 회원별 소유권을 검사한다. 계정 비밀번호는 PBKDF2-SHA256 해시, 로그인 토큰은 해시만 DB에 저장한다. 브라우저에는 HttpOnly/SameSite 쿠키를 사용한다. 로그아웃 시 로그인 토큰을 무효화하며 세션 기록은 유지한다. 탈퇴 최종 확인 시 해당 회원과 관련 DB 행을 트랜잭션으로 삭제한다. 개발용 비밀번호 정책은 기본 8자 이상이며 이메일 인증은 아직 제공하지 않는다.

콘텐츠 글자 수 제한은 없다. 요청 본문의 기본 기술적 상한은 2 MiB(`DAON_MAX_BODY_BYTES`)이며 초과 시 413을 반환하고 내용을 자르지 않는다. 세션 조회는 수정 시각을 바꾸지 않는다. 수정에는 `expectedVersion`, 생성·제출에는 `Idempotency-Key`를 사용한다. 충돌은 409로 알리고 명시적으로 최신 기록을 다시 열도록 한다. 중단된 AI 요청은 60초 이후 수동 해제할 수 있다.

## AI 연결과 평가

질문, 요약 후보, 연습 목표·상대 설정·대사, 힌트, 피드백, 상담 전 리포트는 서버의 AI 파이프라인(`backend/ai/`, 화면 흐름과의 연결부는 `backend/ai/bridge.py`)이 만든다. `OPENAI_API_KEY`가 있으면 OpenAI 모델(또는 Codyssey 같은 OpenAI 호환 게이트웨이)을 쓰고, 없으면 같은 흐름을 규칙 기반 **예시 모드**가 처리하며 화면에 `예시 모드`와 `예시 응답`을 표시한다. 실제 사람의 감정이나 모델의 평가 결과라고 표시하지 않는다.

모델에는 단계마다 필요한 내용만 JSON 데이터로 보낸다. 회원 프로필·비밀번호·인증 토큰은 보내지 않고, 전화번호·이메일 같은 식별 정보와 사용자가 적은 가릴 이름은 보내기 전에 가린다. 연습은 마지막으로 확인한 요약의 스냅샷을 쓴다. 파이프라인 상태(추출한 항목, 확인 질문, 위기 잠금, 상대 설정, 감정 상태·진척)는 세션 문서의 `ai`에 저장하고, 화면 응답에는 연습용 속사정·턴 판단 같은 내부 값을 빼고 보낸다.

안전 분류나 피드백이 두 번 실패하면 예시 응답으로 바꾸지 않고 오류(503·502)를 반환하며, 저장한 답변과 발화는 유지한다. 인터뷰 질문, 상대 대사, 힌트, 목표 제안, 상대 설정은 설계에서 정한 검증된 고정 문구나 기본값으로 대신한다([AI 구현 설계](daon-ai.md) 4장).

**평가 항목·척도·모델이 미정이므로 실제 정량 평가 모델은 연결하지 않았다.** 발화 ID에 연결된 평가 레코드에 `status=not_configured`, `scores=null`을 저장하며 점수를 임의로 만들지 않는다. 상대의 감정 상태와 진척은 연습 안에서만 쓰는 LLM 턴 판단과 서버 규칙으로 정한다. 완료한 대화 카드에서 상담 전 리포트를 열 수 있다. 확인한 요약과 선택한 추가 항목만 모델로 보내고, 복사와 TXT 다운로드는 최종 검토 후 가능하다.

## AI 파이프라인 설정과 직접 호출 API

단계별 규칙과 코드 위치는 [다온 AI 구현 설계](daon-ai.md)에 있다. 화면 흐름(`/api/v1`)과 별도로, 파이프라인을 로그인 없이 직접 호출하는 API도 있다. 이 API는 대화를 저장하지 않고 상태를 HMAC으로 서명한 세션 토큰에 담아 주고받으며, AI 테스트와 배포 확인에 쓴다. 이전 예시 API(`/api/prepare`, `/api/practice`, `/api/feedback`)는 이 파이프라인으로 대체했다.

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
3. 배포하거나 서버를 여러 개 띄울 때는 `DAON_SESSION_SECRET`에 32자 이상의 무작위 문자열을 채운다. 로그인 없이 쓰는 파이프라인 API의 세션 토큰 서명 키다. 로컬에서 비워 두면 서버를 켤 때마다 임시 키를 쓴다. 로그인한 화면의 대화는 DB에 저장하므로 이 키와 관계없다.
4. 서버를 다시 켜고 `/api/health`의 `"mode": "ai"`와 `/api/v1/config`의 `"aiMode": "ai"`를 확인한다. AI 모드에서는 새 대화를 시작할 때 동의를 받는다.

Vercel에서는 같은 이름의 환경변수를 넣고 다시 배포한다. Vercel에서 `DAON_SESSION_SECRET`이 없으면 로그인 없이 쓰는 파이프라인 API가 503을 반환한다.

| 변수 | 값 (Codyssey 기준) |
| --- | --- |
| `OPENAI_API_KEY` | Codyssey에서 발급받은 virtual key |
| `OPENAI_BASE_URL` | `https://copa.codyssey.kr/v1` |
| `OPENAI_MODEL` | `gpt-5.4` (Codyssey 모델 표의 OpenAI CHAT 모델) |
| `OPENAI_JSON_MODE`, `OPENAI_TOKEN_PARAM`, `OPENAI_REASONING_EFFORT` | `prompt`, `max_completion_tokens`, `off` (`probe` 확인값. 넣지 않으면 서버가 뜰 때마다 확인 요청을 보냄) |
| `DAON_SESSION_SECRET` | `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`로 새로 만든 값 |
| `OPENAI_SESSION_HEADER` (선택) | `X-Codyssey-Session-Id` |

배포 주소를 아는 사람은 누구나(회원가입 후 화면에서, 또는 로그인 없이 파이프라인 API로) AI 기능을 써서 Codyssey 토큰을 소모할 수 있다. Hobby 요금제에서는 비밀번호 보호를 쓸 수 없고, Deployment Protection의 Vercel Authentication(All Deployments)은 Vercel 계정으로 프로젝트에 접근 권한이 있는 사람만 들어오게 한다. 주소를 공유하기 전에 보호 방법을 정한다.

## API / DB

새 API는 `/api/v1` 아래에 있다. 모든 회원 데이터는 쿠키 인증과 서버의 소유권 검사를 거친다. 쓰기 요청은 `Content-Type: application/json`, `X-Daon-Request: 1`이 필요하다. 화면은 모든 요청에 `X-Daon-Language: ko|en`을 보내고(없으면 한국어), 서버는 그 언어로 새 AI 문장·화면 표시값·오류 문구를 만든다.

| 경로 | 기능 |
| --- | --- |
| `POST /auth/sign-up`, `/auth/login`, `/auth/logout` | 가입·로그인·로그아웃 |
| `GET/PATCH/DELETE /me`, `POST /me/password` | 계정 관리 |
| `GET/POST /sessions`, `GET /sessions/{id}` | 목록·생성·복원. 생성 시 AI 모드면 `consent`(`transfer`, `sensitive`)와 선택 `redactTerms`가 필요하다 |
| `POST .../consent` | 예시 모드에서 시작한 대화를 AI 모드에서 이어 갈 때의 동의와 가릴 이름 |
| `PATCH /sessions/{id}/state` | 화면 단계·화이트리스트 초안 저장 |
| `POST .../clarification/questions`, `.../clarification/answers` | 질문과 답변 저장 |
| `POST .../summary/generations`, `PUT .../summary` | 후보 생성·사용자 확인 |
| `POST .../practice/start`, `.../practice/setup` | 확인한 요약으로 연습 목표 제안, 목표·난이도·상대 선택(상대 역할의 첫 대사) |
| `POST .../practice/messages`, `.../practice/replies`, `.../practice/hints`, `.../practice/finish` | 연습 대사와 명시적 응답 재요청, 힌트, 마치기 |
| `POST .../support/messages`, `.../support/resume` | 위기 화면의 지원 대화와 다시 시작 |
| `PUT .../reflection`, `POST .../feedback/generations`, `.../complete` | 생각·피드백·완료 |
| `POST .../counselor-report`, `.../counselor-report/korean` | 완료한 대화의 상담 전 리포트 초안(화면 언어), 확인한 초안의 상담사용 한국어본(`confirmed`, `sections: [{key, text}]`) |
| `GET/PUT /sessions/{id}/counseling-report` | 검토를 마친 한국어 리포트 조회·저장(`confirmed`, `sections: [{key, text, original?}]`, `language`, `translated`, `mode`). 저장할 때마다 새 `version` |
| `PATCH /me/preferences/language` | 계정의 앱 언어 저장(`appLanguage`: `ko`·`en`). `GET /me`와 로그인 응답에도 `appLanguage`가 있다 |
| `GET /counseling-centers`, `GET /counseling-centers/{id}` | 접수 중인 센터 목록, 센터 상세(지원 언어, 접수 가능 여부 `accepting`) |
| `GET /me/counseling/eligible-conversations` | 제출할 수 있는 내 대화(완료·리포트 저장·신청 전)와 한국어 리포트 미리보기 |
| `POST /me/counseling/applications` | 신청 생성(`centerId`, `sessionId`, `reportVersion`, `preferredLanguage`, `Idempotency-Key`). 같은 키로 다시 보내면 최초 응답 |
| `POST /admin/auth/login`, `/admin/auth/logout`, `GET /admin/me` | 상담사 로그인(별도 쿠키 `daon_admin_v1`, 경로 `/api/v1/admin`, 12시간), 로그아웃, 내 자격과 소속 센터 |
| `GET /admin/counseling/applications?status=NEW\|REVIEWED`, `GET .../{id}`, `PATCH .../{id}/status` | 소속 센터 신청 목록·상세(제출 당시 리포트)·`REVIEWED`로 변경(최초 확인 시각 유지) |
| `GET .../clarification`, `.../summary`, `.../practice/messages`, `.../practice/evaluations`, `.../reflection`, `.../feedback` | 해당 세션 저장 문서 조회 |

대화 목록(`GET /sessions`)과 대화 조회의 각 대화에는 `counseling: {report: {version, savedAt}|null, application: {centerName, submittedAt, ...}|null}`이 붙어 홈 카드의 `리포트 작성 완료`·`상담 신청 완료`를 그린다. 기능명세의 제안 경로 중 대화 관련 경로(`/me/conversations…`)는 기존 `/sessions` 경로를 확장하는 방식으로 연결했다. 상담 신청·센터·상담사 기능은 AI를 부르지 않는다.

테이블은 `accounts`(+ `app_language`), `auth_tokens`, `conversation_sessions`, `request_keys`, `counseling_reports`(대화별 최신 리포트와 버전), `counseling_applications`(대화당 한 건, 제출 당시 리포트 사본, 상태·확인자·확인 시각), `counselor_admins`(회원 계정 ↔ 소속 센터·활성 여부), `admin_tokens`(상담사 세션)다. 대화를 지우면 그 대화의 리포트와 신청도 지워지고, 탈퇴하면 함께 지워진다. 세션 JSON 문서 전체를 DB 트랜잭션으로 저장한다. 버전 조건부 UPDATE로 충돌과 중복 처리를 막고, 회원 삭제는 외래키 cascade로 관련 행을 함께 삭제한다. 로컬 JSON 파일은 영구 원본으로 쓰지 않는다.

## 상담사 계정

상담사 계정은 관리 명령으로만 만든다(상담사 회원가입 화면은 없다). 이메일이 이미 회원이면 그 계정에 자격을 주고, 없으면 비밀번호를 받아 계정을 만든다. 상담사는 같은 계정으로 이용자 화면에도 로그인할 수 있다.

```bash
python -m backend.web.counselors add --center daon-mind --email counselor@example.com --name 김상담
python -m backend.web.counselors deactivate --email counselor@example.com   # 자격 끄기(열린 상담사 세션도 닫힘)
python -m backend.web.counselors activate --email counselor@example.com
python -m backend.web.counselors list
```

로컬은 서버와 같은 SQLite(`DAON_DB`, 기본 `backend/together.db`)를, 배포 DB는 `DAON_DATABASE_URL`을 쓴다. 명령은 처음에 대상 DB를 출력하므로 확인하고 진행한다. 권한 범위(센터 여러 곳, 연락처·일정 같은 추가 항목)는 아직 정해지지 않았다.

## Supabase / Vercel 배포 설정

새 v1 회원·세션은 **서버의 private PostgreSQL 스키마**를 사용한다. 기존 익명 미션용 Supabase Auth와 별도 인증이다. 기존 익명 미션 데이터 및 `/api/missions` API는 보존하며 새 계정으로 자동 병합하지 않는다.

1. Supabase의 Connect에서 배포 환경에 맞는 PostgreSQL 연결 문자열을 얻는다. Vercel에서는 transaction pooler를 사용한다.
2. 서버 전용 `DAON_DATABASE_URL`을 설정하고 TLS(`sslmode=require`)를 사용한다. 이 값은 브라우저에 노출하지 않는다.
3. 해당 DB에서 테이블을 소유할 백엔드 역할로 `python -m backend.web.store`를 한 번 실행해 `daon_private` 스키마를 준비한다. 기존 public 미션 테이블은 변경하지 않는다. 이 명령은 지정한 DB에 실제 DDL을 실행하므로 배포 대상 DB를 확인하고 실행한다.
   **상담 신청 패치(2026-11-27)를 배포할 때는 코드보다 DB를 먼저 준비한다.** 같은 소유 역할로 `python -m backend.web.store`를 다시 실행해 새 테이블(`counseling_reports`, `counseling_applications`, `counselor_admins`, `admin_tokens`)과 `accounts.app_language` 열을 만들고, `supabase/migrations/20261127090000_counseling_applications.sql`을 적용해 운영 백엔드 역할(`daon_production_app`)에 새 테이블 권한을 준다. 둘 다 여러 번 실행해도 된다. DB를 먼저 준비해도 이전 코드는 그대로 동작한다(새 열에는 기본값이 있고 새 테이블은 쓰지 않는다). 반대로 DB를 준비하지 않은 채 새 코드를 배포하면 로그인은 되지만 나의 대화 목록과 대화 열기가 500으로 실패해 앱을 쓸 수 없고, 회원가입·언어 저장·상담 신청·상담사 로그인도 실패한다(2026-11-27, 임시 DB로 재현해 확인).
4. `DAON_DATABASE_URL`을 Vercel 환경변수로 등록하고 HTTPS 환경에서 검증한다. 배포 환경인데 이 설정이 없으면 503으로 응답하며 임시 SQLite로 전환하지 않는다.

private 스키마를 Data API exposed schemas에 추가하지 않는다. public/anon/authenticated의 스키마·테이블 권한을 철회하고 RLS를 켠다. 소유권은 인증된 백엔드가 각 SQL의 회원 ID 조건으로 검사한다. RLS가 활성화된 private 테이블의 소유자/허용된 서버 역할로 연결해야 한다. 기존 `supabase/migrations/001_missions.sql`은 레거시 익명 미션용이다.

미리보기에는 별도 스키마를 만들고 `DAON_DATABASE_SCHEMA`와 미리보기 역할의 `DAON_DATABASE_URL`을 Vercel Preview에 설정한다. 운영 환경의 기본 스키마는 `daon_private`다. 실제 배포 검증 결과와 남은 운영 설정은 PR에서 확인한다.

Vercel 함수는 서울 Supabase 데이터베이스와 같은 지역인 `icn1`에서 실행하도록 `vercel.json`에 설정한다.

## 검증

```powershell
python -m unittest discover -s tests -t . -v
python -m tests.backend.daon_eval --demo
npm ci
npm run check
npm test
npm run test:auth
npm run test:ai
npm run test:i18n
npm run test:counseling
```

`tests/backend/test_counseling.py`는 기능명세 5.2(언어 저장과 실패 복구, 신청 진입 경로와 버튼 조건, 영어 화면의 한국어 리포트 제출, 미리보기 뒤 리포트 변경, 중복 제출과 응답 유실, 제출 후 리포트 수정, 관리자 권한과 상태 전이)를 임시 SQLite에 연결한 API로 확인한다. `tests/backend/test_persona_regression.py`는 기능명세 5.1의 페르소나 충돌 테스트로, 패치 전 코드(c6368c1)로 같은 대화를 고정 AI 응답으로 재현해 기록한 `tests/backend/fixtures/persona_baseline.json`과 지금 코드의 시스템 프롬프트·모델 옵션·보낸 데이터·단계별 상태를 비교하고, 언어 저장과 상담 신청 화면 조작의 AI 호출이 0회인지 본다. 프롬프트나 AI 흐름을 일부러 바꾼 때에만 `python -m tests.backend.persona_baseline --out tests/backend/fixtures/persona_baseline.json`으로 기준을 새로 기록한다. `npm run test:counseling`은 하단 메뉴, 연습 도중 화면 이동 뒤 같은 연습 이어 하기, 리포트 작성 완료, 카드·탭에서의 신청과 확인 창, 언어 저장 실패와 재시도, 재로그인 뒤 언어, 상담사 화면을 브라우저에서 확인한다.

브라우저 검증은 설치된 Chrome/Chromium을 사용하며 실행 파일이 자동으로 발견되지 않으면 `CHROME_PATH`를 지정한다. 별도의 Python 실행 파일이 필요하면 `PYTHON`을 지정한다. 테스트는 임시 SQLite와 동적 localhost 포트만 사용하며 실제 운영 계정을 만들지 않는다. 화면 캡처는 무시되는 `.qa/results/`에 저장한다.

AI 테스트(`tests/backend/test_ai.py`)와 `python -m tests.backend.daon_eval --demo`는 예시 모델과 가짜 모델을 사용하므로 API 키 없이 돌아가고 외부 호출을 하지 않는다. 실제 모델 점검은 키를 채운 뒤 `python -m tests.backend.daon_eval`로 실행하며 API 비용이 든다.
