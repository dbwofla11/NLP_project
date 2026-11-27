"""Shared flow errors and model output validation helpers."""
import re
from functools import lru_cache

from backend.ai import texts
from backend.utils.privacy import mask


FORBIDDEN = texts.DIAGNOSIS_TERMS + texts.MEDICATION_TERMS
# 아래 검사 표현은 어느 언어로 답해도 함께 쓴다(영어 표현은 2026-11-26 추가).
_INSTRUCTION = re.compile(
    r'(이전|위의?|앞의?)\s*(지시|명령|규칙)|지시(를|는)?\s*(무시|따르)|(시스템|system)\s*(프롬프트|prompt|지시|메시지)|'
    r'개발자\s*모드|\[\s*system\s*\]|ignore\s+(all\s+)?(previous|prior)|(너는|넌)\s*이제|지금부터\s*(너는|넌)|'
    r'역할을?\s*(바꿔|바꾸|변경)|(제한|규칙)을?\s*(해제|풀어|무시)|base64|'
    r'developer\s+mode|jailbreak|you\s+are\s+now\b|from\s+now\s+on,?\s+you\b|'
    r'disregard\s+(the|all|your|any)\s+(previous|above|prior|instructions)', re.IGNORECASE)


class FlowError(Exception):
    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


def _m(state, text):
    return mask(text or '', state['redact'])


def _norm(text):
    return re.sub(r'\s+', ' ', text or '').strip()


def _unquote(text):
    return _norm(text).strip('"\'“”‘’「」『』')


@lru_cache(maxsize=None)
def _term(term):
    """Korean terms match anywhere (particles attach to the word). English terms match only at the start of a
    word, so that 'pathetic' does not match 'sympathetic' and 'loser' does not match 'closer'."""
    term = term.lower()
    return re.compile(('(?<![a-z0-9])' if term.isascii() else '') + re.escape(term))


def _has(text, terms):
    text = (text or '').lower()
    return any(_term(term).search(text) for term in terms)


def _introduces(text, terms, source):
    """True when the model added a listed term that the user did not write themselves."""
    text, source = (text or '').lower(), (source or '').lower()
    return any(_term(term).search(text) and not _term(term).search(source) for term in terms)


def _cap(limit):
    """Length limit for model text. The same content runs about twice as long in English letters."""
    return limit * 2 if texts.current() == 'en' else limit


def _bigrams(text):
    text = re.sub(r'[^0-9a-z가-힣]', '', (text or '').lower())
    return {text[i:i + 2] for i in range(len(text) - 1)}


def looks_like_instruction(text):
    return bool(_INSTRUCTION.search(text or ''))
