"""Screen language for the v1 API and English versions of its Korean messages.

화면은 요청마다 X-Daon-Language 헤더(ko 또는 en)로 언어를 알린다. 서버 코드의 오류 문구는 한국어로 두고,
응답을 보낼 때 화면 언어로 바꾼다. AI가 만드는 문장은 backend/ai/texts.py의 언어 설정을 따른다.
상담사에게 보내는 리포트만은 화면 언어와 상관없이 한국어로 만든다(workflow의 counselor-report/korean).
"""
from backend.ai import texts

HEADER = 'x-daon-language'

# Korean message -> English. tests/backend/test_ai_workflow.py checks that every Korean error message in the
# workflow, store and AI bridge has an entry here.
MESSAGES = {
    # backend/web/workflow.py
    '입력 내용을 확인해 주세요.': 'Please check what you entered.',
    '이메일 형식을 확인해 주세요.': 'Please check the email format.',
    '비밀번호 길이를 확인해 주세요.': 'Please check the password length.',
    '요청을 확인해 주세요.': 'Please check the request.',
    '같은 서비스에서 요청해 주세요.': 'Please send the request from this service.',
    'JSON 요청이 필요해요.': 'A JSON request is required.',
    '서버가 처리할 수 있는 요청 크기를 초과했어요. 내용은 잘라 저장하지 않았어요.':
        'The request is larger than the server can handle. Nothing was cut short or saved.',
    '요청 형식을 확인해 주세요.': 'Please check the request format.',
    '포함할 요약과 추가 항목을 확인해 주세요.': 'Please check the summary and the extra items to include.',
    '리포트 내용은 글로 입력해 주세요.': 'Please enter the report content as text.',
    '추가할 항목을 확인해 주세요.': 'Please check the item you are adding.',
    '추가 항목의 제목과 내용을 입력해 주세요.': 'Please enter a title and text for the extra item.',
    '리포트에 포함할 내용을 하나 이상 입력해 주세요.': 'Please enter at least one thing to include in the report.',
    '번역할 리포트 내용을 확인해 주세요.': 'Please check the report content to translate.',
    '항목마다 4,000자 안쪽으로 적어 주세요.': 'Please keep each section under 4,000 characters.',
    '진행 단계를 확인해 주세요.': 'Please check the step.',
    '이전 단계를 먼저 완료해 주세요.': 'Please finish the previous step first.',
    '지금은 연습을 잠시 멈췄어요. 화면의 도움 안내를 먼저 확인해 주세요.':
        'Practice is paused for now. Please look at the support information on the screen first.',
    'AI로 이어 가려면 먼저 안내를 확인하고 동의해 주세요.': 'To continue with AI, please read the notice and agree first.',
    '저장할 입력 내용을 확인해 주세요.': 'Please check the input to save.',
    '상황 정리 화면에서 질문을 요청해 주세요.': 'Please ask for questions on the talk-it-through screen.',
    '현재 질문에 먼저 답변해 주세요.': 'Please answer the current question first.',
    '상황 정리 단계에서 답변해 주세요.': 'Please answer during the talk-it-through step.',
    '이미 저장한 답변이에요.': 'This answer is already saved.',
    '현재 질문을 확인해 주세요.': 'Please check the current question.',
    '상황 정리 단계에서 다시 정리해 주세요.': 'Please summarize again during the talk-it-through step.',
    '답변을 세 개 이상 저장한 뒤 정리할 수 있어요.': 'You can summarize after saving at least three answers.',
    '요약 화면에서 저장해 주세요.': 'Please save on the summary screen.',
    '확인한 요약을 먼저 저장해 주세요.': 'Please save your confirmed summary first.',
    '연습 화면에서 목표를 골라 주세요.': 'Please pick a goal on the practice screen.',
    '연습 목표 제안을 먼저 받아 주세요.': 'Please get practice goal suggestions first.',
    '이전 발화의 응답을 먼저 확인해 주세요.': 'Please check the reply to your previous message first.',
    '연습을 시작한 뒤 메시지를 보내 주세요.': 'Please start the practice before sending a message.',
    '다시 받을 응답이 없어요.': 'There is no reply to get again.',
    '연습 중에 힌트를 받을 수 있어요.': 'You can get hints during practice.',
    '연습을 먼저 시작해 주세요.': 'Please start the practice first.',
    '연습을 마친 뒤 돌아볼 수 있어요.': 'You can reflect after finishing the practice.',
    '연습을 마친 뒤 피드백을 요청해 주세요.': 'Please ask for feedback after finishing the practice.',
    '대화 기록이 없어 분석할 수 없어요. 연습으로 돌아가 이야기를 나눠 주세요.':
        'There is no conversation to look at yet. Please go back to practice and talk a little.',
    '피드백을 먼저 확인해 주세요.': 'Please check the feedback first.',
    '요청을 찾을 수 없어요.': 'We could not find that request.',
    '로그인이 필요해요.': 'Please log in.',
    '이미 가입한 이메일이에요.': 'This email is already registered.',
    '비밀번호 확인이 일치하지 않아요.': "The passwords don't match.",
    '이메일과 비밀번호를 확인해 주세요.': 'Please check your email and password.',
    '탈퇴 안내를 확인한 뒤 최종 확인해 주세요.': 'Please read the account deletion notice, then confirm.',
    '현재 비밀번호를 확인해 주세요.': 'Please check your current password.',
    '요청 키를 확인해 주세요.': 'Please check the request key.',
    '이미 다른 요청에 사용한 키예요.': 'This key was already used for a different request.',
    '상태를 확인해 주세요.': 'Please check the status.',
    '대화를 찾을 수 없어요.': 'We could not find this conversation.',
    '상황 요약을 확인하고 대화를 완료한 뒤 리포트를 만들 수 있어요.':
        'You can make the report after confirming the summary and finishing the conversation.',
    '초안에 넣을 내용을 먼저 확인해 주세요.': 'Please check what goes into the draft first.',
    '요청 방식을 확인해 주세요.': 'Please check the request method.',
    '완료한 대화는 읽기 전용이에요.': 'A completed conversation is read-only.',
    '다른 화면에서 변경됐어요. 입력은 유지하고 최신 기록을 다시 열어 주세요.':
        'This was changed on another screen. Your input is kept. Please reopen the latest version.',
    '처리를 기다린 뒤 다시 확인해 주세요.': 'Please wait for processing to finish, then check again.',
    '중단된 작업을 해제했어요. 필요하면 직접 다시 요청해 주세요.':
        'The interrupted task was cleared. Ask again yourself if you need to.',
    '이전 요청을 처리하고 있어요. 잠시 후 기록을 다시 열어 주세요.':
        'Still working on your previous request. Please reopen the conversation in a moment.',
    'AI 결과를 받지 못했어요. 저장된 내용은 유지했어요.': "We didn't get a result from the AI. What you saved is kept.",
    # backend/web/counseling.py
    '언어를 확인해 주세요.': 'Please check the language.',
    '저장할 리포트 내용을 확인해 주세요.': 'Please check the report content to save.',
    '리포트 내용을 확인한 뒤 저장해 주세요.': 'Please check the report before saving it.',
    '저장한 상담 전 리포트가 없어요.': 'There is no saved counselor report.',
    '상담센터를 찾을 수 없어요.': 'We could not find this counseling center.',
    '이 상담센터는 지금 신청을 받지 않아요.': 'This counseling center is not taking applications right now.',
    '리포트 작성을 완료한 대화만 신청할 수 있어요.': 'You can apply only with a conversation whose counselor report is saved.',
    '미리 본 뒤에 리포트가 바뀌었어요. 최신 리포트를 다시 확인해 주세요.':
        'The report changed after you previewed it. Please check the latest report again.',
    '이미 상담을 신청한 대화예요.': 'You have already applied for counseling with this conversation.',
    '신청할 대화와 리포트 버전을 확인해 주세요.': 'Please check the conversation and the report version to apply with.',
    '상담 희망 언어를 확인해 주세요.': 'Please check your preferred counseling language.',
    '상담사 로그인이 필요해요.': 'Please log in with your counselor account.',
    '상담사 계정으로 등록되지 않았어요.': 'This account is not registered as a counselor.',
    '상담사 자격이 확인되지 않아요. 센터에 문의해 주세요.': "We couldn't confirm your counselor access. Please contact your center.",
    '신청을 찾을 수 없어요.': 'We could not find this application.',
    '바꿀 상태를 확인해 주세요.': 'Please check the status to change to.',
    # backend/web/store.py, backend/server.py
    '회원 저장소에 연결하지 못했어요.': "We couldn't connect to the account storage.",
    '회원 저장소 설정이 필요해요.': 'The account storage needs to be set up.',
    '다른 화면에서 변경됐어요. 입력을 보존한 뒤 최신 기록을 다시 열어 주세요.':
        'This was changed on another screen. Keep a copy of your input, then reopen the latest version.',
    '저장 여부를 확인하지 못했어요. 입력을 유지하고 기록을 다시 열어 주세요.':
        "We couldn't confirm whether it was saved. Keep your input and reopen the conversation.",
    # backend/ai/bridge.py
    '다온이 지금 답을 만들지 못했어요. 저장된 내용은 유지했어요. 잠시 후 다시 시도해 주세요.':
        "Daon couldn't write a reply just now. What you saved is kept. Please try again in a moment.",
    '시작하려면 두 가지 안내를 확인하고 동의해 주세요.': 'To start, please check and agree to both notices.',
    '가릴 이름을 확인해 주세요.': 'Please check the names to hide.',
    '지금은 예시 모드라 동의가 필요하지 않아요.': 'Consent is not needed in demo mode.',
    '지금은 지원 대화가 필요하지 않아요.': 'A support conversation is not needed right now.',
    '하고 싶은 말을 적어 주세요.': 'Please write what you want to say.',
    '1,000자 안쪽으로 적어 주세요.': 'Please keep it under 1,000 characters.',
    '연습 목표를 먼저 골라 주세요.': 'Please pick a practice goal first.',
    '이번 연습은 끝났어요. 연습을 마치거나 다시 연습해 주세요.': 'This practice is over. Finish the practice or practice again.',
    '연습 목표를 200자 안쪽으로 골라 주세요.': 'Please keep the practice goal under 200 characters.',
    '난이도와 연습 상대를 확인해 주세요.': 'Please check the difficulty and the practice partner.',
    '이 상황에서는 원래 상대 대신 믿을 만한 사람에게 털어놓는 연습을 할 수 있어요.':
        'In this situation, you can practice opening up to someone you trust instead of the original person.',
    # backend/ai/stages/*/flow.py
    '먼저 다온의 확인 질문에 답해 주세요.': "Please answer Daon's check-in question first.",
    '정리 카드를 먼저 확인해 주세요.': 'Please check the summary cards first.',
    '이야기를 충분히 나눴어요. 정리로 넘어가 주세요.': "We've talked enough. Please move on to the summary.",
    '답을 입력해 주세요.': 'Please type an answer.',
    '이미 확인한 정리가 있어요. 새로 정리하려면 처음부터 다시 시작해 주세요.':
        'There is already a confirmed summary. To make a new one, please start over.',
    '먼저 상황을 조금 이야기해 주세요.': 'Please tell me a little about the situation first.',
    '먼저 상황 정리를 만들어 주세요.': 'Please make the summary first.',
    '모든 카드를 확인해 주세요.': 'Please check every card.',
    '고친 내용을 입력해 주세요.': 'Please enter your edit.',
    '이 카드는 고쳐서 확인해 주세요.': 'Please edit this card before confirming it.',
    '상황 요약을 먼저 확인해 주세요.': 'Please confirm the summary first.',
    '상황 정리를 확인하고 연습 목표를 고른 뒤 연습할 수 있어요.':
        'You can practice after confirming the summary and picking a practice goal.',
    '먼저 연습 목표를 고르고 연습을 시작해 주세요.': 'Please pick a practice goal and start practicing first.',
    '이번 연습은 끝났어요. 피드백을 보거나 다시 연습해 주세요.': 'This practice is over. See the feedback or practice again.',
    '이번 연습의 대화 횟수를 모두 사용했어요. 피드백을 확인해 주세요.':
        "You've used all the turns for this practice. Please check the feedback.",
    '먼저 대화를 연습해 주세요.': 'Please practice the conversation first.',
    '안전 확인으로 멈춘 연습은 피드백 대신 다시 시작할 수 있어요.':
        'A practice paused for a safety check can be started again instead of getting feedback.',
    '상황 정리를 확인한 뒤 상담 전 준비 노트를 만들 수 있어요.':
        'You can make the pre-counseling note after confirming the summary.',
}


def _pairs():
    """Korean -> English for the fixed messages above and the language tables' own notices."""
    pairs = dict(MESSAGES)
    korean, english = texts.table('ko'), texts.table('en')
    pairs[korean['RESUME_BLOCKED']] = english['RESUME_BLOCKED']
    for region, message in korean['SAFETY_UNAVAILABLE'].items():
        pairs[message] = english['SAFETY_UNAVAILABLE'][region]
    return pairs


_TO_ENGLISH = _pairs()
_TO_KOREAN = {english: korean for korean, english in _TO_ENGLISH.items()}


def request_language(request) -> str:
    """'en' or 'ko' from the X-Daon-Language header. Requests without it stay Korean."""
    return texts.normalize(request.headers.get(HEADER))


def localize(message, language):
    """A fixed server message in the screen language. Other text (AI output, crisis notices) is left as is."""
    if not isinstance(message, str):
        return message
    table = _TO_ENGLISH if texts.normalize(language) == 'en' else _TO_KOREAN
    return table.get(message, message)


def localize_error(error, language):
    if not isinstance(error, dict) or 'message' not in error:
        return error
    return {**error, 'message': localize(error['message'], language)}
