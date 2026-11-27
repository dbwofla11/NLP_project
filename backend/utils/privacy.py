"""Mask identifying details before any text is sent to the model (설계 2장 원칙 4, 10장).

전화번호, 이메일, 주민등록번호, 카드·계좌번호, 링크, SNS 아이디는 형식으로 찾아 가린다.
실명과 회사명은 형식으로 찾을 수 없으므로 화면에서 관계명으로 쓰도록 안내하고,
사용자가 '가릴 이름'으로 적은 단어를 함께 가린다. 가린 자리의 표시는 화면 언어를 따른다(texts.MASK_LABELS).
"""
import re

from backend.ai import texts

_PATTERNS = [
    (re.compile(r'(?<!\d)\d{6}\s*-\s*[1-8]\d{6}(?!\d)'), 'rrn'),
    (re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+'), 'email'),
    (re.compile(r'(?:https?://|www\.)\S+', re.IGNORECASE), 'link'),
    (re.compile(r'(?<!\d)\d{4}[-\s]\d{4}[-\s]\d{4}[-\s]\d{4}(?!\d)'), 'card'),
    (re.compile(r'(?<![\d-])(?:\+?82[-\s.]?)?0\d{1,2}[-\s.]?\d{3,4}[-\s.]?\d{4}(?![\d-])'), 'phone'),
    (re.compile(r'(?<![\w.@])@[A-Za-z0-9_.]{3,30}'), 'handle'),
]
_ACCOUNT = re.compile(r'(?<![\d-])\d{2,6}(?:-\d{2,8}){2,3}(?![\d-])')
# 상담 전 리포트에서 지우는 연락처: 이메일과 휴대전화 번호
_REPORT_EMAIL = re.compile(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}')
_REPORT_PHONE = re.compile(r'(?<!\d)(?:\+82[- .]?)?0?1[016789][- .]?\d{3,4}[- .]?\d{4}(?!\d)')


def clean_terms(terms) -> list[str]:
    """Normalize user-provided words to hide: 2-30 characters, at most ten, longest first."""
    unique = {term.strip() for term in terms or [] if isinstance(term, str) and 2 <= len(term.strip()) <= 30}
    return sorted(unique, key=len, reverse=True)[:10]


def mask(text: str, terms=()) -> str:
    if not text:
        return ''
    labels = texts.MASK_LABELS
    for term in clean_terms(terms):
        text = text.replace(term, labels['name'])
    for pattern, key in _PATTERNS:
        text = pattern.sub(labels[key], text)
    return _ACCOUNT.sub(lambda match: labels['account'] if sum(ch.isdigit() for ch in match.group()) >= 10
                        else match.group(), text)


def omit_contacts(text: str) -> str:
    """Remove emails and mobile numbers from report text; the marker follows the screen language."""
    labels = texts.REPORT_OMITTED
    return _REPORT_PHONE.sub(labels['phone'], _REPORT_EMAIL.sub(labels['email'], text))


def to_korean_labels(text: str) -> str:
    """Swap English mask and omission labels for Korean ones (the counselor reads the Korean report)."""
    english, korean = texts.table('en'), texts.table('ko')
    for group in ('MASK_LABELS', 'REPORT_OMITTED'):
        for key, label in english[group].items():
            text = text.replace(label, korean[group][key])
    return text
