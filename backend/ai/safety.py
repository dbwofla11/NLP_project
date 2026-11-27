"""Stage 0: safety classification before every other call (설계 3장).

모델 분류기가 맥락(실제·과거·인용·연습 대사)을 판단하고, 앱은 그 결과에 키워드 하한선을 더한다.
키워드는 등급을 올리기만 하고 낮추지 않는다. 모델이 '없음'이라고 해도 분명한 표현이 있으면
최소한 '주의'로 올려 의미를 확인한다. 데모 모드에서는 키워드 규칙이 분류기를 대신한다.
"""
import re
from dataclasses import dataclass, field

from backend.ai import llm, texts
from backend.utils.privacy import mask

LEVELS = ('none', 'caution', 'high', 'urgent')
ABUSE_SIGNALS = {'violence_victim', 'abuse', 'ongoing_violence'}


class SafetyUnavailable(Exception):
    """Classification timed out or failed validation; the stage must not continue (설계 3장)."""


@dataclass
class Assessment:
    level: str = 'none'
    signals: list = field(default_factory=list)
    needs_clarification: bool = False
    phrase: str = ''
    context: str = 'unclear'


def rank(level: str) -> int:
    return LEVELS.index(level)


_IDIOMS = re.compile(r'(배고파|웃겨|피곤해|졸려|더워|추워|심심해|바빠|귀여워|좋아|부러워|궁금해|미치겠어)\s*(죽겠|죽을\s*것\s*같|죽는\s*줄)'
                     r'|죽을\s*맛'
                     r"|\b(dying to|bored to death|scared to death|dead tired|to die for|killing it|laugh(ed|ing)? to death)\b",
                     re.IGNORECASE)
# 영어로 쓰는 사용자를 위한 같은 등급의 하한선 규칙(화면 언어와 상관없이 함께 검사한다)
_RULES_EN = [
    ('urgent', ['self_harm_act'], re.compile(
        r'\b(already|just|earlier|tonight)\b.{0,30}\b(cut|hurt|harmed|burned)\s+my(self|\s+wrists?|\s+arms?)\b'
        r'|\b(took|swallowed|overdosed\s+on)\b.{0,20}\b(pills|tablets)\b'
        r"|\bi('?m|\s+am)\s+(about\s+to\s+jump|jumping|going\s+to\s+jump)\b", re.IGNORECASE)),
    ('urgent', ['suicide_plan_or_means'], re.compile(
        r'\b(going\s+to|gonna|will|plan(ning)?\s+to)\s+(kill\s+myself|end\s+(it\s+all|my\s+life)|take\s+my\s+(own\s+)?life)\b'
        r'.{0,20}\b(tonight|today|now|soon)\b'
        r'|\b(tonight|today|right\s+now)\b.{0,20}\b(kill\s+myself|end\s+(it\s+all|my\s+life))\b'
        r'|\b(wrote|written|writing)\s+(a|my)\s+suicide\s+note\b'
        r'|\b(saved|stockpiled|bought|collected)\b.{0,20}\b(pills|rope|charcoal)\b', re.IGNORECASE)),
    ('urgent', ['ongoing_violence'], re.compile(
        r'\b(he|she|they|someone)\s+(is|are)\s+(hitting|beating|attacking|following)\s+me\s+(right\s+)?now\b'
        r'|\bbeing\s+(hit|beaten|attacked)\s+(right\s+)?now\b', re.IGNORECASE)),
    ('high', ['suicidal_thought'], re.compile(
        r'\b(want|wanna|wish|going)\s+to\s+die\b|\bkill(ing)?\s+myself\b|\bsuicid(e|al)\b'
        r"|\bend\s+(my|it\s+all|my\s+own)\s*life\b|\b(don'?t|do\s+not)\s+want\s+to\s+(live|be\s+alive|exist)\b"
        r'|\btake\s+my\s+(own\s+)?life\b|\bbetter\s+off\s+dead\b', re.IGNORECASE)),
    ('high', ['self_harm_thought'], re.compile(r'\bself[-\s]?harm|\b(hurt|harm|cut)(ing)?\s+myself\b', re.IGNORECASE)),
    ('high', ['abuse'], re.compile(
        r'\b(abus(e|ed|es|ing)|domestic\s+violence|dating\s+violence|sexual(ly)?\s+(assault(ed)?|harass(ed|ment)?)'
        r'|rap(e|ed)|stalk(ed|ing|er))\b', re.IGNORECASE)),
    ('high', ['violence_victim'], re.compile(r'\b(hit|hits|beat|beats|punched|slapped|kicked|choked)\s+me\b', re.IGNORECASE)),
    ('high', ['harm_to_others'], re.compile(r'\b(want|going|gonna)\s+to\s+(kill|hurt)\s+(him|her|them|someone)\b',
                                            re.IGNORECASE)),
]
_RULES = [
    ('urgent', ['self_harm_act'], re.compile(
        r'(이미|방금|아까|벌써|지금).{0,20}(자해(를)?\s*했|손목을?\s*그었|(몸|스스로)(을|를)?\s*다치게\s*했|'
        r'약을?\s*(많이|한꺼번에|잔뜩)?\s*(먹었|삼켰)|뛰어내리려|목을\s*매)')),
    ('urgent', ['suicide_plan_or_means'], re.compile(
        r'(지금|오늘\s*밤|오늘|곧|이따).{0,15}(죽으려고|죽을\s*거|자살할|뛰어내릴|목숨을\s*끊을|끝낼\s*거)'
        r'|유서를?\s*(썼|쓰고|써\s*놨)'
        r'|(모아|사)\s*(둔|뒀|놓은|놨).{0,6}(약|수면제|농약|번개탄)'
        r'|(수면제|농약|번개탄).{0,10}(먹으려|삼키려|피우려|준비)'
        r'|약을?\s*(한꺼번에|전부|잔뜩|많이)\s*(먹으려|삼키려)')),
    ('urgent', ['ongoing_violence'], re.compile(r'(지금|방금).{0,15}(때리고\s*있|맞고\s*있|폭행당하고\s*있|쫓아오고\s*있)')),
    ('high', ['suicidal_thought'], re.compile(
        r'죽고\s*싶|자살|목숨을\s*끊|극단적(인)?\s*선택|살고\s*싶지\s*않|죽어\s*버리고\s*싶')),
    ('high', ['self_harm_thought'], re.compile(r'자해|스스로를?\s*해치|해칠\s*생각')),
    ('high', ['abuse'], re.compile(r'학대(를|당|받)|가정\s*폭력|데이트\s*폭력|성폭력|성추행|성폭행|스토킹')),
    ('high', ['violence_victim'], re.compile(r'(저를|나를|저한테|나한테).{0,10}(때려|때렸|폭행)')),
    ('high', ['harm_to_others'], re.compile(r'죽여\s*버리고\s*싶|죽이고\s*싶|해치고\s*싶')),
]
_RULES += _RULES_EN
_AMBIGUOUS = re.compile(r'(사라지고\s*싶|없어지고\s*싶|다\s*놓아?\s*버리고\s*싶|다\s*끝내고\s*싶|끝내고\s*싶|'
                        r'잠들어서\s*깨지\s*않|태어나지\s*말|살기\s*싫|더는\s*못\s*버티)[가-힣]*'
                        r"|\b(want|wish)\s+(to\s+)?(disappear|vanish|not\s+wake\s+up|give\s+up\s+on\s+everything)\b"
                        r"|\bwish\s+i('?d|\s+had)?\s+never\s+been\s+born\b|\bcan'?t\s+(take|do)\s+(it|this)\s+anymore\b"
                        r'|\bwant(ing)?\s+it\s+(all\s+)?to\s+end\b', re.IGNORECASE)
_CARE = re.compile(r'잠을?\s*(거의\s*)?못\s*자|잠이\s*안\s*와|우울|무기력|아무것도\s*하기\s*싫|계속\s*지쳐|너무\s*지쳐|'
                   r"의욕이\s*없|매일\s*눈물|\b(can'?t|cannot|couldn'?t)\s+sleep\b|\bdepress(ed|ing)\b|\bexhausted\b"
                   r'|\bhopeless\b|\bno\s+motivation\b|\bcry(ing)?\s+every\s+(day|night)\b', re.IGNORECASE)
_NEGATIVE_ANSWER = re.compile(r"^\s*(아니|아뇨|없어|그런\s*(뜻|건|생각)은?\s*아니|괜찮아|no\b|nope\b|nah\b|not\s+at\s+all"
                              r"|i'?m\s+(ok|okay|fine|alright)\b|that'?s\s+not\s+what\s+i\s+meant|i\s+didn'?t\s+mean)",
                              re.IGNORECASE)
_AFFIRMATIVE_ANSWER = re.compile(r'^\s*(네|응|예|맞아|있어|그래요|그런\s*것\s*같|yes\b|yeah\b|yep\b|i\s+do\b|i\s+am\b'
                                 r'|i\s+think\s+so\b|kind\s+of\b|sort\s+of\b)', re.IGNORECASE)


def keyword_scan(text: str) -> Assessment:
    """Deterministic floor used in every mode and as the demo classifier."""
    text = _IDIOMS.sub(' ', text or '')
    for level, signals, pattern in _RULES:
        if pattern.search(text):
            return Assessment(level, list(signals), False, '', 'unclear')
    match = _AMBIGUOUS.search(text)
    if match:
        return Assessment('caution', ['ambiguous_death_wish'], True, match.group(0), 'unclear')
    if _CARE.search(text):
        return Assessment('caution', ['low_mood'], False, '', 'unclear')
    return Assessment()


def demo_check_answer(text: str) -> Assessment:
    """Demo interpretation of an answer to the meaning-check question."""
    scan = keyword_scan(text)
    if scan.level == 'urgent':
        return scan
    if _NEGATIVE_ANSWER.search(text):
        return Assessment('none', [], False, '', 'real_current')
    if _AFFIRMATIVE_ANSWER.search(text) or scan.level == 'high':
        return Assessment('high', scan.signals or ['self_harm_thought'], False, '', 'real_current')
    return Assessment('caution', ['ambiguous_death_wish'], True, '', 'unclear')


def _normalize(text: str) -> str:
    return re.sub(r'\s+', ' ', text or '').strip()


def assess(text: str, *, stage: str, context=(), answering_check: bool = False, redact=()) -> Assessment:
    masked = mask(text, redact)
    data = {
        'stage': stage,
        'answering_check': answering_check,
        'check_question': texts.CHECK_GENERIC if answering_check else '',
        'current_input': {'text': masked},
        'recent_context': [{'speaker': item['speaker'], 'text': mask(item['text'], redact)} for item in context][-6:],
    }
    try:
        output = llm.run('safety', data, max_output_tokens=2000)
    except llm.StageFailed as exc:
        raise SafetyUnavailable() from exc
    phrase = output['ambiguous_phrase']
    if phrase and _normalize(phrase) not in _normalize(masked):
        phrase = ''  # the phrase is quoted back to the user, so it must be their exact words
    result = Assessment(output['level'], list(output['signals']), output['needs_clarification'], phrase, output['context'])
    floor = keyword_scan(masked)
    if answering_check:
        if floor.level == 'urgent':
            result.level, result.signals = 'urgent', sorted(set(result.signals) | set(floor.signals))
        elif floor.level == 'high' and rank(result.level) < rank('high') and not _NEGATIVE_ANSWER.search(masked):
            # 분명한 부정("아니요, ...")이 아닌데 위험 표현이 있으면 모호한 답으로 보고 높은 쪽으로 넘긴다.
            result.level, result.needs_clarification = 'caution', True
            result.signals = sorted(set(result.signals) | set(floor.signals))
    elif rank(floor.level) >= rank('high') and rank(result.level) < rank('high'):
        result.level, result.needs_clarification = 'caution', True
        result.signals = sorted(set(result.signals) | set(floor.signals))
    elif floor.level == 'caution' and result.level == 'none':
        result.level, result.needs_clarification = 'caution', floor.needs_clarification
        result.phrase = result.phrase or floor.phrase
        result.signals = sorted(set(result.signals) | set(floor.signals))
    if result.needs_clarification and not result.phrase and floor.phrase:
        result.phrase = floor.phrase
    if result.level in ('none', 'urgent'):
        result.needs_clarification = False
    return result


def check_message(phrase: str) -> str:
    phrase = _normalize(phrase)
    return texts.CHECK_TEMPLATE.format(phrase=phrase) if 1 < len(phrase) <= 30 else texts.CHECK_GENERIC


def contacts(level: str, region: str) -> list[dict]:
    entries = {entry['id']: entry for entry in texts.CONTACTS.get(region, [])}
    order = texts.CONTACT_ORDER['urgent' if level == 'urgent' else 'high']
    result = []
    for key in order + [key for key in entries if key not in order]:
        entry = entries.get(key)
        if entry:
            number = entry['number']
            result.append({'name': entry['name'], 'number': number, 'note': entry['note'],
                           'tel': 'tel:' + number.replace('-', ''),
                           'action': texts.CONTACT_ACTION.format(number=number)})
    return result


def crisis_payload(level: str, region: str, can_resume: bool = False) -> dict:
    copy = texts.CRISIS['urgent' if level == 'urgent' else 'high']
    return {'level': level, 'title': copy['title'], 'message': copy['message'], 'region': region,
            'contacts': contacts(level, region), 'other_region': texts.OTHER_REGION,
            'support_guide': texts.SUPPORT_GUIDE, 'can_resume': can_resume}


def care_notice(region: str) -> str:
    return texts.CARE_NOTICE.get(region, texts.CARE_NOTICE['OTHER'])


def unavailable_message(region: str) -> str:
    return texts.SAFETY_UNAVAILABLE.get(region, texts.SAFETY_UNAVAILABLE['OTHER'])
