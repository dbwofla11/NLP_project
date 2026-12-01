# 다온 AI

## 문제 정의

### 풀려는 문제

- 대상은 친구나 연인과 갈등을 겪고 교내 상담을 고민하는 대학생
- 갈등 뒤 힘들다는 건 알지만, 왜 힘든지 스스로 설명하기 어려움
- 상담을 받아볼 만한 고민인지 판단하기 어렵고, 첫 상담에서도 무슨 말부터 꺼낼지 막막함
- 고민을 정리하는 단계부터 첫 상담까지 이어 주는 과정이 필요

### 근거

- 숭실대 상담센터 인터뷰에서 위와 같은 어려움이 상담을 받으러 오는 학생에게 가장 흔하고, 상담사도 다루기 까다로운 사례라는 의견을 들음

| 확인하려는 문제 | 조사 결과 |
| --- | --- |
| 대인관계가 대학생의 스트레스 요인인가? | 인천대 2025년 재학생 실태조사에서 최근 경험한 스트레스 중 대인관계는 21.7%. 친구나 연인과의 갈등보다 넓은 범주. [인천대 대학생활상담센터 자료, 본문 p. 1](https://inu.ac.kr/bbs/econ/1795/384120/download#page=2) |
| 상담센터 이용 의향과 이용하지 않으려는 이유는? | 강원대 춘천캠퍼스 2024학년도 신입생 응답자 1,772명 중 38.8%가 이용 의향에 ‘잘 모르겠다’고 답함. 이용 의향이 없던 312명 중에는 ‘고민이 심각하지 않아서’가 42.0%(131명)로 가장 많았음. [강원대 신입생 실태조사, 표 29~30](https://pharmacy.kangwon.ac.kr/cms/etcResourceDown.do?key=%24cms%24EwBmBYAIGcBcFcAmBTAdrG8BOA3ZBPAOgAdEAzIA&site=%24cms%24A4CwhgTgtmDGCeQ) |

### 기존 대안과 다온이 채우려는 공백

| 기존 대안 | 지원하는 부분 | 다온이 채우려는 공백 |
| --- | --- | --- |
| Wysa | 구조화된 질문으로 감정을 탐색. 임상 프로그램에서는 동의를 받아 평가·임상 질문의 응답 요약을 기관에 공유 가능. | 친구나 연인과의 구체적인 갈등 장면을 역할극으로 돌아보고, 그때 발견한 어려움을 학생이 확인한 첫 상담 메모로 정리. [Wysa 공식 FAQ](https://www.wysa.com/faq) · [임상 프로그램 FAQ](https://www.wysa.com/faq-clinical-program) |
| Rosebud | 일기에 후속 질문을 던지고, 상담에 가져갈 주간 리포트와 첫 상담 준비 가이드를 제공. | 기록한 갈등 장면을 역할극으로 연습하고, 새로 알게 된 점을 첫 교내 상담에서 다룰 주제로 정리. [후속 질문 기능](https://help.rosebud.app/tools-for-growth/dig-deeper) · [상담 준비와 주간 리포트](https://www.rosebud.app/blog/how-to-prepare-for-therapy) · [첫 상담 가이드](https://www.rosebud.app/blog/first-therapy-session) |
| Yoodli | AI 페르소나와 어려운 대화를 연습하고 말의 명확성이나 어조에 대한 피드백을 제공. | 역할극 후 무엇이 힘들었고 어떤 도움을 받고 싶은지 돌아보고, 첫 상담에서 꺼낼 말로 정리. [Yoodli 공식 역할극 안내](https://yoodli.ai/blog/chat-based-roleplays-use-cases) |
| 숭실대 상담센터 | 상담 신청을 접수하고 접수면접과 심리검사를 거쳐 심리상담을 제공. | 신청을 고민할 때부터 첫 면접 전까지 사건, 감정, 생활에 미친 영향, 상담에서 다루고 싶은 내용을 학생이 자기 말로 정리. [숭실대 상담센터 이용안내](https://counsel.ssu.ac.kr/%EC%84%BC%ED%84%B0%EC%95%88%EB%82%B4/%EC%9D%B4%EC%9A%A9%EC%95%88%EB%82%B4-%EB%B0%8F-%EC%A0%88%EC%B0%A8/) |

- Wysa는 국내 App Store에 등록돼 있음. 국내 대학 상담센터 신청으로 이어지는 경로는 공개 안내에서 확인하기 어려움. [한국 App Store](https://apps.apple.com/kr/app/wysa-mental-wellbeing-ai/id1166585565) · [Wysa 공식 FAQ](https://www.wysa.com/faq)

## 솔루션

1. 상황 정리. AI가 앞선 답을 바탕으로 하나씩 질문하고, 학생은 자신의 감정과 힘들었던 상황을 구체적으로 정리.
2. AI 대화 연습. 정리한 장면을 역할극으로 연습하며 자신의 말과 행동을 돌아보고, 무엇이 힘들었는지 한 번 더 구체화.
3. 상담 템플릿 작성. 상담사 요청을 반영해 상황 정리와 대화 연습에서 알게 된 내용을 상담 전에 정해진 양식에 작성.
4. 상담 신청과 예약. 작성한 리포트로 상담센터에 신청. 현재 MVP는 예시 센터의 신청 접수와 상담사 확인까지 구현. 실제 센터 연동과 일정 예약은 후속 계획.

- 숭실대 상담센터는 상담 전에 학생이 상황을 양식에 정리해 오길 바랐고, 가상 대화 도구가 있다면 써 볼 의향이 있다고 답함
- 목표는 학생이 자기 상황을 이해하고, 상담받을지 스스로 결정해 필요할 때 제때 상담을 받도록 돕는 것

## 아키텍처

### 페르소나

![grill-me 방식의 상황 정리에서 AI 목표 제안, 상대역 설정, 대화 연습과 피드백으로 이어지는 흐름](docs/architecture/persona.png)

- 상황 정리 인터뷰는 grill-me를 참고했습니다. 앞선 답을 보고 한 번에 하나씩 묻고, 안전 분류를 거친 답변에서 사건과 감정, 바라는 점 등을 뽑아 요약합니다.
- 학생이 요약을 확인하면 AI가 연습 목표를 제안합니다. 학생은 후보를 고르거나 직접 입력할 수 있습니다.
- 확인한 요약과 학생이 고른 목표, 난이도, 연습 상대를 바탕으로 상대역의 말투와 속사정, 첫 대사, 걸리는 점을 설정합니다.
- 연습 중에는 발화마다 안전 분류를 합니다. 연습을 계속하면 AI가 발화를 판단하고 서버가 상대의 감정과 진척을 갱신한 뒤 상대역이 답합니다. 연습 후에는 학생이 실제로 한 말을 바탕으로 피드백합니다.
- [Figma 원본](https://www.figma.com/design/N4XrzVLUJIhYAdd8gVtwc9/?node-id=278-175) · [AI 구현 설계](docs/daon-ai.md)

### 프론트·서버

![브라우저에서 Vercel의 FastAPI에 요청하고, 서버가 Supabase에 저장하거나 외부 모델을 호출하는 구조](docs/architecture/frontend-server.png)

- 학생과 상담사 화면은 HTML, CSS, JavaScript로 만들었습니다. FastAPI가 정적 파일과 `/api/v1`을 제공합니다.
- `/api/v1`에서 인증, 대화, 리포트, 상담 신청을 처리합니다. AI 응답은 `backend/ai`에서 생성합니다.
- 배포 환경은 서울 리전의 Vercel과 Supabase PostgreSQL을 쓰고, 로컬에서는 SQLite를 씁니다. API 키가 없으면 외부 모델을 호출하지 않고 규칙 기반 예시 모드로 동작합니다.
- [Figma 원본](https://www.figma.com/design/N4XrzVLUJIhYAdd8gVtwc9/?node-id=278-212) · [구현·배포 안내](docs/together-mvp.md)

## 주요 화면 목업

- 가상의 학생 Alex가 영어로 친구와의 갈등을 정리합니다. 한국어 리포트를 검토하고 희망 상담 언어를 영어로 골라 제출하는 예시입니다.
- 로컬 예시 모드에서 캡처했습니다. 한국어 제출본에는 직접 검토해 입력한 예시 문장을 넣었습니다.

| 상황 정리 | AI 대화 연습 |
| :---: | :---: |
| <img src="docs/screenshots/01-situation-interview.png" alt="영어로 갈등 상황을 묻고 답하는 화면" width="295"> | <img src="docs/screenshots/02-practice.png" alt="친구 역할을 맡은 다온 AI에게 감정과 부탁을 전하는 화면" width="295"> |
| 앞선 답을 보고<br>질문을 하나씩 합니다 | 같은 장면에서 친구에게<br>감정과 바라는 점을 전합니다 |
| 연습 피드백 | 상담 전 리포트 |
| <img src="docs/screenshots/03-feedback.png" alt="연습에서 실제로 보낸 영어 문장을 인용하는 피드백 화면" width="295"> | <img src="docs/screenshots/04-counselor-report.png" alt="영어 화면에서 저장한 한국어 상담 전 리포트 화면" width="295"> |
| 실제로 쓴 문장을 인용해<br>다음에 돌아볼 점을 짚어 줍니다 | 상담사에게 보낼<br>한국어 본문을 확인하고 고칩니다 |
| 학생의 상담 신청 | 센터 상담사의 제출본 확인 |
| <img src="docs/screenshots/05-application.png" alt="영어 상담을 선택하고 한국어 리포트를 미리 보는 신청 화면" width="295"> | <img src="docs/screenshots/06-counselor-review.png" alt="희망 언어와 제출 당시 한국어 리포트를 함께 보는 상담사 화면" width="295"> |
| 희망 상담 언어와 제출할<br>한국어 리포트를 확인합니다 | 소속 센터의 제출본을 읽고<br>확인 완료로 표시합니다 |
