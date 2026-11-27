"""Pre-counseling report draft and Korean translation."""
import re

from backend.ai import llm, texts
from backend.ai.schemas import OutputInvalid
from backend.ai.stages.common import FORBIDDEN, FlowError, _introduces, _m, _norm, looks_like_instruction
from backend.ai.stages.safety.flow import _require_no_pending, safety_view, screen_text
from backend.ai.stages.summary.flow import _card_lines


# 상담 전 준비 노트의 항목. 제목은 화면 언어를 따른다(texts.NOTE_TITLES).
NOTE_SECTIONS = ['talk_about', 'what_happened', 'thoughts_feelings_actions', 'unknowns', 'help_wanted']
_NOTE_EXCLUDED = re.compile(r'안전\s*분류|위기\s*등급|연습용\s*설정|safety\s+(classification|level)|crisis\s+level'
                            r'|practice\s+(setting|backstory)', re.IGNORECASE)


def note(state, help_wanted=''):
    summary = state['summary']
    if not summary or not summary['confirmed']:
        raise FlowError(409, '상황 정리를 확인한 뒤 상담 전 준비 노트를 만들 수 있어요.')
    _require_no_pending(state)
    help_wanted = _norm(help_wanted)
    view = safety_view(state)
    if help_wanted:
        ok, view = screen_text(state, help_wanted, 'note')
        if not ok:
            return {'safety': view}
    lines = _card_lines(summary)
    data = {'confirmed_summary': {key: [_m(state, line) for line in value] for key, value in lines.items()},
            'user_notes': _m(state, state['extra_notes']), 'help_wanted_input': _m(state, help_wanted)}
    user_words = ' '.join([line for value in data['confirmed_summary'].values() for line in value]
                          + [data['user_notes'], data['help_wanted_input']])

    def validate(output, final):
        output = {key: _m(state, _norm(value)) for key, value in output.items()}
        for key, value in output.items():
            if _introduces(value, FORBIDDEN, user_words) or _NOTE_EXCLUDED.search(value) \
                    or looks_like_instruction(value):
                if not final:
                    raise OutputInvalid(f'note field {key} has excluded content')
                output[key] = ''  # 확인할 수 없거나 넣으면 안 되는 항목은 비워 둔다
        if not help_wanted:
            output['help_wanted'] = ''  # 사용자가 직접 밝혔을 때만 적는다
        return output

    def fallback():
        from backend.ai.demo import DemoModel
        return validate(DemoModel().generate(task='note', system='', data=data, schema={}), True)
    output = llm.run('note', data, validate=validate, fallback=fallback)
    sections = [{'key': key, 'title': texts.NOTE_TITLES[key], 'text': output[key]} for key in NOTE_SECTIONS]
    text = '\n\n'.join(f"[{section['title']}]\n{section['text']}" for section in sections)
    return {'note': {'sections': sections, 'text': text}, 'safety': view}


def translate_note(state, sections):
    """Korean version of a note the user wrote and checked in another language, for the Korean counselor.

    뜻을 옮기기만 한다. 사용자가 이미 확인한 글이므로 진단어 검사 대신 지시문·보안 표식만 막고,
    가림 표시는 한국어 표시로 바꾼다. 번역할 수 없으면 오류로 알린다(기본값 없음).
    """
    from backend.utils.privacy import to_korean_labels
    data = {'sections': [{'key': item['key'], 'text': _m(state, item['text'])} for item in sections]}
    source = {item['key']: item['text'] for item in data['sections']}

    def validate(output, final):
        result = {}
        for item in output['sections']:
            if item['key'] in source and item['key'] not in result:
                result[item['key']] = to_korean_labels(_norm(item['text']))
        if set(result) != set(source):
            raise OutputInvalid('translated sections do not match')
        for key, text in result.items():
            if bool(source[key].strip()) != bool(text) or looks_like_instruction(text):
                raise OutputInvalid(f'translation of {key} is empty or instruction-like')
        return {'sections': [{'key': key, 'text': result[key]} for key in source]}
    return llm.run('translate_report', data, validate=validate)
