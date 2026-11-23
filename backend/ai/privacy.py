"""Mask identifying details before any text is sent to the model (설계 2장 원칙 4, 10장).

전화번호, 이메일, 주민등록번호, 카드·계좌번호, 링크, SNS 아이디는 형식으로 찾아 가린다.
실명과 회사명은 형식으로 찾을 수 없으므로 화면에서 관계명으로 쓰도록 안내하고,
사용자가 '가릴 이름'으로 적은 단어를 함께 가린다.
"""
import re

NAME_MASK = '[가린 이름]'
_PATTERNS = [
    (re.compile(r'(?<!\d)\d{6}\s*-\s*[1-8]\d{6}(?!\d)'), '[주민등록번호]'),
    (re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+'), '[이메일]'),
    (re.compile(r'(?:https?://|www\.)\S+', re.IGNORECASE), '[링크]'),
    (re.compile(r'(?<!\d)\d{4}[-\s]\d{4}[-\s]\d{4}[-\s]\d{4}(?!\d)'), '[카드번호]'),
    (re.compile(r'(?<![\d-])(?:\+?82[-\s.]?)?0\d{1,2}[-\s.]?\d{3,4}[-\s.]?\d{4}(?![\d-])'), '[전화번호]'),
    (re.compile(r'(?<![\w.@])@[A-Za-z0-9_.]{3,30}'), '[아이디]'),
]
_ACCOUNT = re.compile(r'(?<![\d-])\d{2,6}(?:-\d{2,8}){2,3}(?![\d-])')


def _account(match):
    return '[계좌번호]' if sum(ch.isdigit() for ch in match.group()) >= 10 else match.group()


def clean_terms(terms) -> list[str]:
    """Normalize user-provided words to hide: 2-30 characters, at most ten, longest first."""
    unique = {term.strip() for term in terms or [] if isinstance(term, str) and 2 <= len(term.strip()) <= 30}
    return sorted(unique, key=len, reverse=True)[:10]


def mask(text: str, terms=()) -> str:
    if not text:
        return ''
    for term in clean_terms(terms):
        text = text.replace(term, NAME_MASK)
    for pattern, label in _PATTERNS:
        text = pattern.sub(label, text)
    return _ACCOUNT.sub(_account, text)
