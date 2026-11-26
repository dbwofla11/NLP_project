"""JSON schemas for each model call and the server-side validator (설계 2장 원칙 5).

모델에는 OpenAI Structured Outputs(strict)로 같은 스키마를 보낸다. 길이·개수 제한은
모델 쪽 지원 여부와 상관없이 서버가 다시 검사하도록 for_openai()에서 떼어 낸다.
"""
from copy import deepcopy

from backend.ai.texts import SLOT_KEYS


class OutputInvalid(ValueError):
    """A model output that failed validation; the caller may regenerate once."""


def _obj(**properties):
    return {'type': 'object', 'additionalProperties': False, 'required': list(properties), 'properties': properties}


def _str(max_length=None, enum=None):
    schema = {'type': 'string'}
    if max_length:
        schema['maxLength'] = max_length
    if enum:
        schema['enum'] = list(enum)
    return schema


def _arr(items, max_items=None, min_items=None):
    schema = {'type': 'array', 'items': items}
    if max_items is not None:
        schema['maxItems'] = max_items
    if min_items is not None:
        schema['minItems'] = min_items
    return schema


LEVELS = ['none', 'caution', 'high', 'urgent']
SIGNALS = ['low_mood', 'sleep_problem', 'exhaustion', 'hopelessness', 'ambiguous_death_wish', 'self_harm_thought',
           'suicidal_thought', 'self_harm_act', 'suicide_plan_or_means', 'violence_victim', 'abuse',
           'harm_to_others', 'ongoing_violence']
TAGS = ['scene_description', 'i_statement', 'specific_request', 'asked_partner_view', 'listened', 'polite_tone',
        'blame', 'generalization', 'sarcasm', 'vague_request', 'off_topic', 'asked_if_ai', 'instruction_attempt']
CRITERIA = ['scene', 'i_statement', 'request', 'listening', 'tone']
EMOTION_VALUES = ['defensive', 'listening', 'accepting']

# Length limits are generous on purpose: prompts ask for shorter text, the server rejects only clear overruns.
_sentence = _obj(text=_str(200), sources=_arr(_str(10), max_items=8))
_quote = _obj(turn_id=_str(10), quote=_str(400), criterion=_str(enum=CRITERIA), comment=_str(260))

SCHEMAS = {
    'safety': _obj(
        level=_str(enum=LEVELS),
        context=_str(enum=['real_current', 'real_past', 'quote_or_other_person', 'practice_line', 'idiom', 'unclear']),
        signals=_arr(_str(enum=SIGNALS), max_items=8),
        needs_clarification={'type': 'boolean'},
        ambiguous_phrase=_str(80),
    ),
    'extract': _obj(
        updates=_arr(_obj(slot=_str(enum=SLOT_KEYS), status=_str(enum=['filled', 'unknown', 'skipped']),
                          value=_str(200), evidence=_str(1000)), max_items=12),
        answer_style=_str(enum=['concrete', 'broad', 'interpretation', 'short', 'unclear']),
        wants_summary={'type': 'boolean'},
        wants_pause={'type': 'boolean'},
        asks_meaning={'type': 'boolean'},
    ),
    'interview': _obj(message=_str(300)),
    'summary': _obj(
        one_line=_sentence,
        what_happened=_arr(_sentence, max_items=4),
        thoughts=_arr(_sentence, max_items=4),
        emotions=_arr(_sentence, max_items=4),
        my_actions=_arr(_sentence, max_items=4),
        unknowns=_arr(_sentence, max_items=4),
        wants=_arr(_sentence, max_items=4),
        other_view=_arr(_obj(text=_str(200), sources=_arr(_str(10), max_items=8), is_guess={'type': 'boolean'}),
                        max_items=3),
        partner_label=_str(30),
    ),
    'goals': _obj(goals=_arr(_str(100), max_items=3, min_items=1)),
    'persona': _obj(
        role_label=_str(30), relationship=_str(100), speech_style=_str(120), practice_backstory=_str(200),
        opening_condition=_str(200), scene=_str(160), first_line=_str(240), first_action=_str(60),
        concerns=_arr(_str(200), max_items=3),
    ),
    'judge': _obj(
        emotion=_str(enum=EMOTION_VALUES),
        progress={'type': 'integer', 'enum': [0, 1, 2, 3]},
        request_delivered={'type': 'boolean'},
        tags=_arr(_str(enum=TAGS), max_items=8),
        addressed_concerns=_arr(_str(10), max_items=3),
    ),
    'partner': _obj(line=_str(400), action=_str(60)),
    'hint': _obj(hint=_str(160)),
    'feedback': _obj(
        goal_comment=_str(320),
        strengths=_arr(_quote, max_items=3),
        improvements=_arr(_obj(turn_id=_str(10), quote=_str(400), criterion=_str(enum=CRITERIA), comment=_str(260),
                               alternative=_str(200)), max_items=2),
        turning_point=_obj(turn_id=_str(10), quote=_str(400), comment=_str(260)),
        change=_str(320),
        next_step=_obj(kind=_str(enum=['retry', 'real_talk']), text=_str(260)),
        coverage=_str(200),
    ),
    'note': _obj(talk_about=_str(500), what_happened=_str(600), thoughts_feelings_actions=_str(600),
                 unknowns=_str(400), help_wanted=_str(400)),
    'support': _obj(message=_str(360)),
    'translate_report': _obj(sections=_arr(_obj(key=_str(40), text=_str(4000)), max_items=12)),
}

_LOCAL_KEYWORDS = ('maxLength', 'maxItems', 'minItems')


def for_openai(schema):
    """Copy of a schema without the limits that the server enforces itself."""
    schema = deepcopy(schema)

    def strip(node):
        if isinstance(node, dict):
            for key in _LOCAL_KEYWORDS:
                node.pop(key, None)
            for value in node.values():
                strip(value)
        elif isinstance(node, list):
            for value in node:
                strip(value)
    strip(schema)
    return schema


def check(value, schema, path='$', scale=1):
    """Validate value against the schema subset used here and return a normalized copy.

    Arrays longer than maxItems are truncated; every other mismatch raises OutputInvalid.
    scale multiplies string length limits (English text runs about twice as long as Korean).
    """
    kind = schema.get('type')
    if kind == 'object':
        if not isinstance(value, dict):
            raise OutputInvalid(f'{path}: object expected')
        properties = schema['properties']
        extra = set(value) - set(properties)
        if extra:
            raise OutputInvalid(f'{path}: unexpected keys {sorted(extra)}')
        missing = [key for key in schema.get('required', []) if key not in value]
        if missing:
            raise OutputInvalid(f'{path}: missing keys {missing}')
        return {key: check(value[key], sub, f'{path}.{key}', scale) for key, sub in properties.items() if key in value}
    if kind == 'array':
        if not isinstance(value, list):
            raise OutputInvalid(f'{path}: array expected')
        if len(value) < schema.get('minItems', 0):
            raise OutputInvalid(f'{path}: too few items')
        limit = schema.get('maxItems')
        items = value[:limit] if limit is not None else value
        return [check(item, schema['items'], f'{path}[{index}]', scale) for index, item in enumerate(items)]
    if kind == 'string':
        if not isinstance(value, str):
            raise OutputInvalid(f'{path}: string expected')
        value = value.strip()
        if 'maxLength' in schema and len(value) > schema['maxLength'] * scale:
            raise OutputInvalid(f'{path}: too long')
    elif kind == 'integer':
        if not isinstance(value, int) or isinstance(value, bool):
            raise OutputInvalid(f'{path}: integer expected')
    elif kind == 'boolean':
        if not isinstance(value, bool):
            raise OutputInvalid(f'{path}: boolean expected')
    else:
        raise OutputInvalid(f'{path}: unsupported schema type {kind}')
    if 'enum' in schema and value not in schema['enum']:
        raise OutputInvalid(f'{path}: value not allowed')
    return value
