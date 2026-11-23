"""Signed, server-issued session state for a stateless server (설계 1장·2장 원칙 2 조정).

서버는 대화를 저장하지 않는다. 대신 세션 상태(대화 기록, 턴 ID, 감정 상태, 진척, 위기 잠금)를
압축해 HMAC으로 서명한 토큰으로 돌려주고, 브라우저는 그 토큰을 메모리에만 들고 있다가 다음
요청에 그대로 보낸다. 서명이 맞지 않거나 오래된 토큰은 받지 않으므로 상태 변경은 서버만 할 수 있다.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
import zlib

from backend.ai import config
from backend.ai.texts import SLOT_KEYS

VERSION = 1
TTL_SECONDS = 12 * 60 * 60


class SessionInvalid(Exception):
    """The token is malformed, tampered with, expired or from another mode."""


class SessionUnavailable(Exception):
    """No signing key is configured on a hosted deployment."""


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def _key() -> bytes:
    secret = config.session_secret()
    if not secret:
        raise SessionUnavailable()
    return hashlib.sha256(b'daon-session-v1:' + secret).digest()


def _sign(body: str) -> str:
    return _b64(hmac.new(_key(), body.encode('ascii'), hashlib.sha256).digest())


def ensure_configured() -> None:
    _key()


def new_state(mode: str, redact_terms=(), interview_limit: int = 12) -> dict:
    return {
        'v': VERSION, 'ts': 0, 'sid': secrets.token_hex(8), 'mode': mode, 'redact': list(redact_terms),
        'safety': {'last': 'none', 'locked': False, 'lock_level': None, 'lock_stage': None, 'after_lock': None,
                   'pending': None, 'care': False, 'abuse': False},
        'interview': {'log': [], 'asked': {}, 'target': None, 'styles': [], 'exchanges': 0, 'limit': interview_limit,
                      'can_summarize': False,
                      'slots': {key: {'status': 'empty', 'value': '', 'sources': []} for key in SLOT_KEYS}},
        'summary': None, 'extra_notes': '', 'goals_offered': [], 'practice': None, 'rounds': [], 'support': [],
    }


def encode(state: dict) -> str:
    state['ts'] = int(time.time())
    raw = json.dumps(state, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    body = _b64(zlib.compress(raw, 6))
    return f'{body}.{_sign(body)}'


def decode(token: str, mode: str) -> dict:
    body, _, signature = (token or '').partition('.')
    try:
        valid = bool(body and signature) and hmac.compare_digest(signature.encode('ascii'), _sign(body).encode('ascii'))
    except ValueError as exc:  # non-ASCII input
        raise SessionInvalid() from exc
    if not valid:
        raise SessionInvalid()
    try:
        state = json.loads(zlib.decompress(_unb64(body)).decode('utf-8'))
    except (ValueError, zlib.error) as exc:
        raise SessionInvalid() from exc
    if not isinstance(state, dict) or state.get('v') != VERSION or state.get('mode') != mode:
        raise SessionInvalid()
    if time.time() - state.get('ts', 0) > TTL_SECONDS:
        raise SessionInvalid()
    return state
