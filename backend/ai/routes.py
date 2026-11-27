"""HTTP endpoints for the Daon AI flow. Every successful response carries a new signed state token."""
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from backend.ai import config, flow, llm, safety, session
from backend.utils.privacy import clean_terms

router = APIRouter(prefix='/api')
MAX_TOKEN = 800_000
EXPIRED = '대화 세션이 만료되었거나 확인할 수 없어요. 처음부터 다시 시작해 주세요.'


@router.get('/health')
def health():
    # mode: 'ai'면 OpenAI 모델, 'demo'면 키가 없어 규칙 기반 예시 모델로 동작한다.
    # relay: Codyssey처럼 OpenAI로 중계하는 게이트웨이를 쓰면 그 주소(동의 안내에 표시).
    mode = config.ai_mode()
    return {'status': 'ok', 'mode': mode, 'relay': config.relay_host() if mode == 'ai' else ''}


def _strip(value: str) -> str:
    return (value or '').strip()


def _required(value: str) -> str:
    value = (value or '').strip()
    if not value:
        raise ValueError('empty field')
    return value


class Consent(BaseModel):
    transfer: bool = False   # 대화 내용이 해외 AI API로 전송되는 것을 확인함
    sensitive: bool = False  # 민감정보 처리에 별도로 동의함


class Token(BaseModel):
    state: str = Field(min_length=10, max_length=MAX_TOKEN)


class PrepareBody(BaseModel):
    state: str | None = Field(default=None, max_length=MAX_TOKEN)
    action: Literal['answer', 'skip'] = 'answer'
    message: str = Field(default='', max_length=1000)
    consent: Consent = Field(default_factory=Consent)
    redact_terms: list[str] = Field(default_factory=list, max_length=10)
    _clean = field_validator('message')(_strip)


class CardDecision(BaseModel):
    key: str = Field(max_length=30)
    status: Literal['ok', 'edited', 'rejected']
    text: str = Field(default='', max_length=500)


class ConfirmBody(Token):
    cards: list[CardDecision] = Field(max_length=10)
    extra: str = Field(default='', max_length=500)


class StartBody(Token):
    goal: str = Field(min_length=1, max_length=100)
    difficulty: Literal['easy', 'normal', 'hard'] = 'normal'
    partner: Literal['original', 'trusted'] = 'original'
    _clean = field_validator('goal')(_required)


class MessageBody(Token):
    message: str = Field(min_length=1, max_length=1000)
    _clean = field_validator('message')(_required)


class NoteBody(Token):
    help_wanted: str = Field(default='', max_length=300)


class SupportBody(Token):
    action: Literal['message', 'resume'] = 'message'
    message: str = Field(default='', max_length=1000)
    region: Literal['', 'KR', 'OTHER'] = ''
    _clean = field_validator('message')(_strip)


def _error(status: int, message: str, **extra):
    return JSONResponse(status_code=status, content={'error': message, **extra})


def _handle(token, work, *, allow_locked=False, create=None):
    """Open (or create) the session, run one flow step and return the re-signed state."""
    try:
        session.ensure_configured()
        state = create() if create else session.decode(token, config.ai_mode())
        llm.bind_session(state['sid'])
        if state['safety']['locked'] and not allow_locked:
            # 안전 분기는 언제나 종료, 힌트, 다시 하기보다 앞선다.
            body = {'error': '지금은 연습을 잠시 멈췄어요.', 'safety': flow.safety_view(state)}
            return JSONResponse(status_code=423, content={'mode': state['mode'], 'state': session.encode(state), **body})
        result = work(state)
        return JSONResponse(content={'mode': state['mode'], 'state': session.encode(state), **result})
    except session.SessionUnavailable:
        return _error(503, '대화 세션 설정(DAON_SESSION_SECRET)이 필요해요. 운영자에게 알려 주세요.', code='session_unavailable')
    except session.SessionInvalid:
        return _error(401, EXPIRED, code='session_expired')
    except safety.SafetyUnavailable:
        return _error(503, safety.unavailable_message(config.region()), code='safety_unavailable')
    except flow.FlowError as exc:
        return _error(exc.status, exc.message, **exc.extra)
    except llm.StageFailed:
        return _error(503, '다온이 지금 답을 만들지 못했어요. 잠시 후 다시 시도해 주세요.', code='ai_unavailable')


@router.post('/prepare')
def prepare(body: PrepareBody):
    """Stage 1: one interview exchange. The first call (no state) starts a session."""
    if body.state is not None:
        return _handle(body.state, lambda state: flow.interview_step(state, body.action, body.message))
    if body.action != 'answer' or not body.message:
        return _error(400, '대화 상황을 입력해 주세요.')
    mode = config.ai_mode()
    if mode == 'ai' and not (body.consent.transfer and body.consent.sensitive):
        return _error(400, '시작하려면 두 가지 안내를 확인하고 동의해 주세요.', code='consent_required')
    return _handle(None, lambda state: flow.interview_step(state, 'answer', body.message),
                   create=lambda: session.new_state(mode, clean_terms(body.redact_terms), flow.MAX_INTERVIEW))


@router.post('/summary')
def summary(body: Token):
    return _handle(body.state, flow.make_summary)


@router.post('/summary/confirm')
def confirm_summary(body: ConfirmBody):
    decisions = [card.model_dump() for card in body.cards]
    return _handle(body.state, lambda state: flow.confirm_summary(state, decisions, body.extra))


@router.post('/practice/start')
def practice_start(body: StartBody):
    return _handle(body.state, lambda state: flow.start_practice(state, body.goal, body.difficulty, body.partner))


@router.post('/practice')
def practice(body: MessageBody):
    return _handle(body.state, lambda state: flow.practice_turn(state, body.message))


@router.post('/practice/hint')
def practice_hint(body: Token):
    return _handle(body.state, flow.hint)


@router.post('/feedback')
def feedback(body: Token):
    return _handle(body.state, flow.feedback)


@router.post('/note')
def note(body: NoteBody):
    return _handle(body.state, lambda state: flow.note(state, body.help_wanted))


@router.post('/support')
def support(body: SupportBody):
    """Crisis-screen conversation and the explicit 'start again' choice (설계 3장)."""
    if body.action == 'resume':
        return _handle(body.state, flow.resume, allow_locked=True)
    if not body.message:
        return _error(400, '하고 싶은 말을 적어 주세요.')
    region = body.region or config.region()
    return _handle(body.state, lambda state: flow.support(state, body.message, region), allow_locked=True)
