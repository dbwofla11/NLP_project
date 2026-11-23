# NLP_project
자연어처리 수업 프로젝트 

## 다온 AI 시연 MVP

Notion 기능·이벤트·DB 설계와 Figma 목업을 반영한 웹앱입니다. 로그인 → 나의 대화 → 고민 입력 → 상황 정리 → 수정 가능한 요약 → AI 대화 연습 → 전체 기록 돌아보기 → 피드백으로 이어집니다. 회원별 DB에 초안과 진행 상태를 저장하고 복원합니다. 질문, 요약, 연습 상대, 피드백, 상담 전 리포트는 `backend/ai/`의 AI 파이프라인(안전 분류, 상황 인식 인터뷰, 상황 정리, 연습 목표와 상대 역할, 근거 있는 피드백, 상담 전 준비 노트)이 만들고, 모든 입력은 먼저 안전 분류를 거칩니다. `OPENAI_API_KEY`가 있으면 OpenAI 모델로, 없으면 같은 흐름이 규칙 기반 예시 모드로 동작합니다. 정량 평가 모델은 아직 연결하지 않았습니다. 프론트엔드는 `frontend/`, 백엔드는 `backend/`에 있습니다. 실행 방법과 배포 설정은 [다온 AI MVP 안내](docs/together-mvp.md), AI 구조는 [다온 AI 구현 설계](docs/daon-ai.md)를 참고하세요.

## 현재 프로젝트 상태
현재 아이디어를 구상하고 프로젝트 주제를 정하는 단계입니다. 아래 아이디어들은 주제 선정을 위한 후보입니다.

## 수업 최종 목표
생활 속에서 반복되는 문제를 찾고, 자연어 처리 기법으로 해결 가능한 형태로 정의하고 구현합니다.

## 수업 내용
- 일상 속 문제를 관찰하고 사용자·상황·피해를 구체화합니다.
- 문제에 맞는 자연어 처리 기법을 선택해 해결 방안을 구현하고 검증합니다.

## 아이디어 목록
| 번호 | 아이디어 후보 | 상세 기획 |
|---:|---|---|
| 1 | 인스타그램 인플루언서 사칭 계정 탐지 | [문서](ideas/01_instagram_impersonation.md) |
| 2 | 비전문가의 최신 세법 확인 | [문서](ideas/02_tax_law_guidance.md) |
| 3 | 외국인·청년 임차인의 부동산 계약 이해 | [문서](ideas/03_rental_contract_support.md) |
| 4 | 외국인의 체류·행정 정보 이해 | [문서](ideas/04_immigration_admin_support.md) |
| 5 | 소규모 사업자의 소방기관 사칭·미인증 제품 거래 회피 | [문서](ideas/05_fire_product_fraud.md) |
| 6 | 스미싱 의심 문자 탐지 | [문서](ideas/06_smishing_detection.md) |
| 7 | 낚시성 뉴스 제목 탐지 | [문서](ideas/07_clickbait_news.md) |
| 8 | 스마트 버스정류장 알리미 | [문서](ideas/08_smart_bus_stop.md) |
| 9 | 예비 기술창업팀의 근거 기반 사업계획서 검증·공동작성 | [문서](ideas/09_startup_plan_validation.md) |
| 10 | 멀티모달 협업 공유 공간 | [문서](ideas/10_collaboration_workspace.md) |
| 11 | 경기 맥락을 반영한 스포츠 영상 자동 해설 | [문서](ideas/11_sports_video_commentary.md) |
| 12 | AI 답변 재사용 가능성 판정 | [문서](ideas/12_ai_answer_reuse.md) |
