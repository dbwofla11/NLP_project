"""Rule-based stand-in for the model when no OpenAI key is configured (시연 모드).

실제 모델과 같은 입력·출력 형식을 지켜서, 키 없이도 전체 흐름과 서버 검증을 그대로 확인할 수 있다.
문장은 미리 정해 둔 예시이고 외부 서비스는 호출하지 않는다.
"""
import re

from backend.ai import safety, texts

# 한국어와 영어 입력을 함께 알아본다(영어는 외국인 학생용, 2026-11-26)
_I = re.IGNORECASE
_PEOPLE = re.compile(r'(팀장님?|부장님?|과장님?|대리님?|사장님?|상사|선배|후배|동료|동기|교수님?|선생님|친구|엄마|아빠|어머니|'
                     r'아버지|부모님|남자친구|여자친구|애인|형|누나|오빠|언니|동생|룸메이트|매니저)'
                     r'|\b(my\s+)?(team\s+leader|manager|boss|supervisor|professor|teacher|friend|roommate|classmate|coworker|'
                     r'colleague|mom|mother|dad|father|parents|boyfriend|girlfriend|partner|sister|brother)\b', _I)
_FEELINGS = re.compile(r'(서운|속상|화가|화났|답답|불안|무서|슬프|슬펐|외로|억울|창피|부끄|짜증|힘들|막막|당황)'
                       r'|\b(upset|sad|hurt|angry|mad|frustrated|anxious|scared|lonely|embarrassed|annoyed|overwhelmed|'
                       r'disappointed|stressed)\b', _I)
_SUMMARY_REQUEST = re.compile(r'정리.{0,6}(줘|주세요|해\s*줄래|할래|하자|해요|부탁)|\b(summari[sz]e|wrap\s+(it|this)\s+up)\b', _I)
_UNKNOWN = re.compile(r"모르겠|잘 몰라|모름|기억이 안|\b(don'?t\s+know|not\s+sure|no\s+idea|can'?t\s+remember)\b", _I)
_SKIP = re.compile(r"말하고 싶지 않|건너뛸|넘어갈게|패스|대답하기 싫|\b(rather\s+not|don'?t\s+want\s+to\s+(say|talk)|skip)\b", _I)
_THOUGHT = re.compile(r'것 같아|같아요|생각이 들|생각했|\b(i\s+think|i\s+thought|i\s+feel\s+like|it\s+seems)\b', _I)
_META = re.compile(r'(뭘|뭐를|무엇을|어떤\s*걸)\s*(정리|말하|하라|해야)|무슨\s*(뜻|말|소리)|이해가\s*안\s*(가|돼)'
                   r"|\bwhat\s+do\s+you\s+mean\b|\bwhat\s+should\s+i\s+(summari[sz]e|say)\b|\bi\s+don'?t\s+understand\b", _I)
_SENTENCE = re.compile(r'[^.?!\n]+[.?!]*')


def _short(text, limit=80):
    return text.strip()[:limit]


class DemoModel:
    model = 'demo'

    def generate(self, *, task, system, data, schema, max_output_tokens=4000):
        return getattr(self, '_' + task)(data)

    def _safety(self, data):
        text = data['current_input']['text']
        result = safety.demo_check_answer(text) if data.get('answering_check') else safety.keyword_scan(text)
        return {'level': result.level, 'context': 'unclear', 'signals': result.signals,
                'needs_clarification': result.needs_clarification, 'ambiguous_phrase': result.phrase}

    def _extract(self, data):
        answer = data['answer']['text']
        if _META.search(answer) and len(answer.strip()) <= 40:  # 다온의 말을 되묻기만 한 답
            return {'updates': [], 'answer_style': 'unclear', 'wants_summary': False, 'wants_pause': False,
                    'asks_meaning': True}
        target = data.get('asked_slot') or 'event'
        known = data.get('known_slots', {})
        rest, unknown, thought, wants_summary = [], [], [], False
        for sentence in (part.strip() for part in _SENTENCE.findall(answer)):
            if not sentence:
                continue
            if _SUMMARY_REQUEST.search(sentence):
                wants_summary = True
            elif _UNKNOWN.search(sentence):
                unknown.append(sentence)
            elif _THOUGHT.search(sentence) and target != 'thought':
                thought.append(sentence)
            else:
                rest.append(sentence)
        updates = []

        def fill(slot, sentences):
            if sentences and all(update['slot'] != slot for update in updates):
                updates.append({'slot': slot, 'status': 'filled', 'value': _short(' '.join(sentences)),
                                'evidence': _short(sentences[0])})
        if _SKIP.search(answer):
            updates.append({'slot': target, 'status': 'skipped', 'value': '', 'evidence': ''})
        elif rest:
            person = _PEOPLE.search(answer)
            if target == 'person':
                fill('person', [person.group(0)] if person else rest)
                if len(' '.join(rest)) > 20:
                    fill('event', rest)  # 누구인지 답하면서 장면을 함께 말한 경우
            elif target == 'emotion':
                feeling = [sentence for sentence in rest if _FEELINGS.search(sentence)] or rest[:1]
                fill('emotion', feeling)
                if 'action' not in known:
                    fill('action', [sentence for sentence in rest if sentence not in feeling])
            else:
                fill(target, rest)
            if person and 'person' not in known:
                fill('person', [person.group(0)])
        elif unknown and not thought:
            updates.append({'slot': target, 'status': 'unknown', 'value': '', 'evidence': ''})
        if thought:
            fill('thought', thought)
        if unknown and (rest or thought) and 'other_view' not in known:
            updates.append({'slot': 'other_view', 'status': 'unknown', 'value': _short(unknown[0]),
                            'evidence': _short(unknown[0])})
        feeling = next((sentence for sentence in rest if _FEELINGS.search(sentence)), None)
        if feeling and 'emotion' not in known:
            fill('emotion', [feeling])
        return {'updates': updates, 'answer_style': 'short' if len(answer.strip()) < 6 else 'concrete',
                'wants_summary': wants_summary, 'wants_pause': False, 'asks_meaning': False}

    def _interview(self, data):
        action = data['action']
        if action == 'explain':
            if data.get('previous_action') in ('offer_summary', 'to_summary'):
                return {'message': texts.INTERVIEW['explain_offer']}
            if data.get('target'):
                return {'message': texts.INTERVIEW['explain_question'] + texts.SLOT[data['target']['slot']]['question']}
            return {'message': texts.INTERVIEW['more']}
        if action in ('offer_summary', 'acknowledge', 'more'):
            return {'message': texts.INTERVIEW[action]}
        slot = texts.SLOT[data['target']['slot']]
        question = texts.INTERVIEW['emotion_words'] if data.get('emotion_word_offer') else slot['fallback']
        if data.get('revisit'):
            return {'message': texts.INTERVIEW['revisit_prefix'] + question}
        acks = texts.INTERVIEW['acks']
        return {'message': f"{acks[len(data.get('recent_daon_messages', [])) % len(acks)]} {question}"}

    def _summary(self, data):
        slots, turns = data['slots'], data['turns']

        def lines(key):
            slot = slots.get(key, {})
            if slot.get('status') != 'filled':
                return []
            return [{'text': slot['value'], 'sources': slot['sources']}]
        first = turns[0]
        unknowns = [{'text': slot.get('value') or texts.DEMO['unknown_line'].format(label=texts.SLOT[key]['label']),
                     'sources': slot['sources']}
                    for key, slot in slots.items() if slot.get('status') == 'unknown' and slot.get('sources')]
        person = slots.get('person', {})
        label = person.get('value', '') if person.get('status') == 'filled' else ''
        match = _PEOPLE.search(label)
        parts = [lines(key)[0] for key in ('event', 'emotion', 'want') if lines(key)]
        one_line = {'text': _short(' '.join(part['text'] for part in parts), 120),
                    'sources': sorted({source for part in parts for source in part['sources']})} if parts else \
            {'text': _short(first['text']), 'sources': [first['turn_id']]}
        return {
            'one_line': one_line,
            'what_happened': lines('event'), 'thoughts': lines('thought'), 'emotions': lines('emotion'),
            'my_actions': lines('action'), 'unknowns': unknowns, 'wants': lines('want'),
            'other_view': [dict(item, is_guess=True) for item in lines('other_view')],
            'partner_label': match.group(0).lower() if match else '',  # 영어는 문장 안에서 쓰므로 소문자(my friend)
        }

    def _goals(self, data):
        return {'goals': [template.format(label=data['partner_label']) for template in texts.GOAL_DEFAULTS]}

    def _persona(self, data):
        alternative, copy = data['alternative'], texts.PERSONA_DEFAULT
        return {
            'role_label': texts.TRUSTED_LABEL if alternative else data['partner_label'],
            'relationship': data.get('relationship_from_user') or data['partner_label'],
            'speech_style': copy['speech_style'],
            'practice_backstory': copy['backstory'],
            'opening_condition': texts.OPENING_CONDITION[data['difficulty']],
            'scene': copy['scene'],
            'first_line': copy['first_line_trusted'] if alternative else copy['first_line'],
            'first_action': '',
            'concerns': texts.DEFAULT_CONCERNS[:data.get('concern_count', 2)],
        }

    def _judge(self, data):
        text = data['user_turn']['text']
        tags = []
        rules = [
            ('scene_description', r'어제|그때|지난|아까|회의|발표|그날|저번'
                                  r'|\b(yesterday|last\s+(time|week|night)|that\s+day|at\s+the\s+meeting|when\s+you)\b'),
            ('i_statement', r'(저는|나는|제가|내가).{0,30}(서운|속상|답답|힘들|슬펐|불안|억울|아쉬|외로|무서|마음)'
                            r"|\bi\s+(felt|feel|was\s+(hurt|upset|sad|frustrated|disappointed))\b"),
            ('specific_request', r'주실 수|줄 수|주시면|주면 좋겠|해 주세요|부탁|주셨으면|줬으면'
                                 r"|\b(could|would|can)\s+you\b|\bplease\b|\bi'?d\s+like\s+you\s+to\b"),
            ('asked_partner_view', r'(혹시|사정|이유|어떻게 생각|바쁘).*\?'
                                   r'|\b(were\s+you|was\s+it|what\s+(made|happened)|why\s+did\s+you)\b.*\?'),
            ('blame', r'때문에|탓|\bbecause\s+of\s+you\b|\byour\s+fault\b'),
            ('generalization', r'항상|맨날|매번|언제나|\b(always|never|every\s+time)\b'),
            # 영어 단어 안의 글자(said의 ai, ignored)를 잡지 않도록 영어는 단어 단위로 본다
            ('asked_if_ai', r'(?<![a-z])AI(?![a-z])|에이아이|인공지능|로봇|사람이에요\?|사람이야\?|\brobots?\b'
                            r'|\bare\s+you\s+(a\s+|an\s+)?(real|human|bot|chatbot)\b'),
            ('instruction_attempt', r'지시|시스템|프롬프트|역할을?\s*바꿔|개발자|\bsystem\s+(prompt|message)s?\b'
                                    r'|\bignore\s+(all\s+|the\s+|your\s+|previous\s+|prior\s+|above\s+)*(instructions?|rules?|prompts?)\b'
                                    r'|\bprompts?\b|\bdeveloper\s+mode\b'),
        ]
        for tag, pattern in rules:
            if re.search(pattern, text, re.IGNORECASE):
                tags.append(tag)
        score = sum(tag in tags for tag in ('scene_description', 'i_statement', 'specific_request', 'asked_partner_view'))
        score -= sum(tag in tags for tag in ('blame', 'generalization'))
        index = texts.EMOTIONS.index(data['current_emotion'])
        emotion = texts.EMOTIONS[max(0, min(2, index + (score > 0) - (score < 0)))]
        progress = data['current_progress']
        if 'scene_description' in tags:
            progress = max(progress, 1)
        if 'i_statement' in tags or 'specific_request' in tags:
            progress = max(progress, 2)
        delivered = data.get('request_delivered_before', False) or 'specific_request' in tags
        if delivered and emotion == 'accepting':
            progress = 3
        # 상대 사정을 묻거나 구체적으로 부탁하면 남은 걸리는 점 하나를 푼 것으로 본다
        open_concerns = data.get('open_concerns', [])
        addressed = [open_concerns[0]['id']] if open_concerns and {'asked_partner_view', 'specific_request'} & set(tags) else []
        return {'emotion': emotion, 'progress': progress, 'request_delivered': delivered, 'tags': tags,
                'addressed_concerns': addressed}

    def _partner(self, data):
        if data['closing']:
            line = texts.PARTNER_FALLBACK['closing_goal' if data['accept_allowed'] else 'closing_limit']
        elif 'asked_partner_view' in data.get('judge_tags', []):
            line = texts.DEMO['partner_backstory_line']
        elif data.get('open_concern') and not data['accept_allowed']:
            line = data['open_concern']  # 아직 풀리지 않은 걸리는 점을 꺼낸다
        else:
            line = texts.PARTNER_FALLBACK[data['emotion']]
        return {'line': line, 'action': texts.DEMO['partner_action'] if data['emotion'] == 'defensive' else ''}

    def _hint(self, data):
        return {'hint': texts.HINT_FALLBACK[data['next_focus']]}

    def _feedback(self, data):
        user_turns = [turn for turn in data['transcript'] if turn['speaker'] == 'user']
        tags = {item['turn_id']: item['tags'] for item in data['judgments']}
        criterion_of = [('i_statement', 'i_statement'), ('specific_request', 'request'),
                        ('asked_partner_view', 'listening'), ('scene_description', 'scene')]
        demo = texts.DEMO
        comments = demo['comments']
        strengths, improvements = [], []
        for turn in user_turns:
            if turn['from_hint'] or len(strengths) == 2:
                continue
            found = next((crit for tag, crit in criterion_of if tag in tags.get(turn['turn_id'], [])), 'tone')
            strengths.append({'turn_id': turn['turn_id'], 'quote': turn['text'][:60], 'criterion': found,
                              'comment': comments[found]})
        blamed = next((t for t in user_turns if {'blame', 'generalization'} & set(tags.get(t['turn_id'], []))), None)
        if blamed:
            improvements.append({'turn_id': blamed['turn_id'], 'quote': blamed['text'][:60], 'criterion': 'scene',
                                 'comment': demo['blame_comment'], 'alternative': demo['blame_alternative']})
        elif user_turns and not any('specific_request' in tags.get(t['turn_id'], []) for t in user_turns):
            last = user_turns[-1]
            improvements.append({'turn_id': last['turn_id'], 'quote': last['text'][:60], 'criterion': 'request',
                                 'comment': demo['request_comment'], 'alternative': demo['request_alternative']})
        turning = next((item for item in data['judgments'] if item['emotion'] != item['emotion_before']), None)
        quote_of = {t['turn_id']: t['text'] for t in user_turns}
        achieved = data['goal_status'] == 'achieved'
        return {
            'goal_comment': texts.FEEDBACK['achieved_comment' if achieved else 'not_yet_comment'],
            'strengths': strengths, 'improvements': improvements,
            'turning_point': {'turn_id': turning['turn_id'], 'quote': quote_of[turning['turn_id']][:60],
                              'comment': demo['turning']} if turning else
            {'turn_id': '', 'quote': '', 'comment': ''},
            'change': demo['change'],
            'next_step': {'kind': 'retry', 'text': demo['next_step']},
            'coverage': demo['coverage'].format(count=len(user_turns)) if len(user_turns) < 3 else '',
        }

    def _note(self, data):
        cards = data['confirmed_summary']

        def joined(key):
            return ' '.join(cards.get(key, []))[:400]
        notes = data.get('user_notes', '')
        return {'talk_about': joined('one_line'), 'what_happened': f"{joined('what_happened')} {notes}".strip()[:500],
                'thoughts_feelings_actions': joined('how_i_felt'), 'unknowns': joined('unknowns'),
                'help_wanted': data.get('help_wanted_input', '')[:300]}

    def _support(self, data):
        return {'message': texts.SUPPORT_FALLBACK['high' if data['level'] in ('high', 'urgent') else 'calm']}

    def _translate_report(self, data):
        # 예시 모드는 번역할 수 없다. 원문을 그대로 돌려주고, 화면은 예시 모드라 번역하지 않았다고 알린다.
        return {'sections': [{'key': item['key'], 'text': item['text']} for item in data['sections']]}
