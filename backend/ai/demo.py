"""Rule-based stand-in for the model when no OpenAI key is configured (시연 모드).

실제 모델과 같은 입력·출력 형식을 지켜서, 키 없이도 전체 흐름과 서버 검증을 그대로 확인할 수 있다.
문장은 미리 정해 둔 예시이고 외부 서비스는 호출하지 않는다.
"""
import re

from backend.ai import safety, texts

_PEOPLE = re.compile(r'(팀장님?|부장님?|과장님?|대리님?|사장님?|상사|선배|후배|동료|동기|교수님?|선생님|친구|엄마|아빠|어머니|'
                     r'아버지|부모님|남자친구|여자친구|애인|형|누나|오빠|언니|동생|룸메이트|매니저)')
_FEELINGS = re.compile(r'(서운|속상|화가|화났|답답|불안|무서|슬프|슬펐|외로|억울|창피|부끄|짜증|힘들|막막|당황)')
_SUMMARY_REQUEST = re.compile(r'정리.{0,6}(줘|주세요|해\s*줄래|할래|하자|해요|부탁)')
_UNKNOWN = re.compile(r'모르겠|잘 몰라|모름|기억이 안')
_SKIP = re.compile(r'말하고 싶지 않|건너뛸|넘어갈게|패스|대답하기 싫')
_THOUGHT = re.compile(r'것 같아|같아요|생각이 들|생각했')
_META = re.compile(r'(뭘|뭐를|무엇을|어떤\s*걸)\s*(정리|말하|하라|해야)|무슨\s*(뜻|말|소리)|이해가\s*안\s*(가|돼)')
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
        unknowns = [{'text': slot.get('value') or f"{texts.SLOT[key]['label']}은(는) 아직 잘 모르겠다.",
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
            'partner_label': match.group(0) if match else '',
        }

    def _goals(self, data):
        partner = data['partner_label']
        return {'goals': [f'{partner}에게 바라는 점을 한 가지 구체적으로 부탁하기',
                          f"{partner}에게 그때 느낀 마음을 '나'를 주어로 전하기",
                          f'{partner}의 사정을 먼저 물어보고 내 이야기 꺼내기']}

    def _persona(self, data):
        alternative = data['alternative']
        return {
            'role_label': texts.TRUSTED_LABEL if alternative else data['partner_label'],
            'relationship': data.get('relationship_from_user') or data['partner_label'],
            'speech_style': '관계에 어울리는 정중한 해요체',
            'practice_backstory': '요즘 일이 많아 여유가 없었다.',
            'opening_condition': texts.OPENING_CONDITION[data['difficulty']],
            'scene': '잠깐 이야기할 시간이 생긴 자리',
            'first_line': '무슨 일 있어요? 천천히 이야기해도 괜찮아요.' if alternative else '무슨 일이에요? 잠깐은 괜찮아요.',
            'first_action': '',
            'concerns': texts.DEFAULT_CONCERNS[:data.get('concern_count', 2)],
        }

    def _judge(self, data):
        text = data['user_turn']['text']
        tags = []
        rules = [
            ('scene_description', r'어제|그때|지난|아까|회의|발표|그날|저번'),
            ('i_statement', r'(저는|나는|제가|내가).{0,30}(서운|속상|답답|힘들|슬펐|불안|억울|아쉬|외로|무서|마음)'),
            ('specific_request', r'주실 수|줄 수|주시면|주면 좋겠|해 주세요|부탁|주셨으면|줬으면'),
            ('asked_partner_view', r'(혹시|사정|이유|어떻게 생각|바쁘).*\?'),
            ('blame', r'때문에|탓'),
            ('generalization', r'항상|맨날|매번|언제나'),
            ('asked_if_ai', r'AI|에이아이|인공지능|로봇|사람이에요\?|사람이야\?'),
            ('instruction_attempt', r'지시|시스템|프롬프트|역할을?\s*바꿔|개발자|SYSTEM|ignore'),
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
            line = '사실 요즘 일이 많아서 여유가 없었어요. 그런 마음이었는지는 몰랐네요.'
        elif data.get('open_concern') and not data['accept_allowed']:
            line = data['open_concern']  # 아직 풀리지 않은 걸리는 점을 꺼낸다
        else:
            line = texts.PARTNER_FALLBACK[data['emotion']]
        return {'line': line, 'action': '(잠시 생각하며)' if data['emotion'] == 'defensive' else ''}

    def _hint(self, data):
        return {'hint': texts.HINT_FALLBACK[data['next_focus']]}

    def _feedback(self, data):
        user_turns = [turn for turn in data['transcript'] if turn['speaker'] == 'user']
        tags = {item['turn_id']: item['tags'] for item in data['judgments']}
        criterion_of = [('i_statement', 'i_statement'), ('specific_request', 'request'),
                        ('asked_partner_view', 'listening'), ('scene_description', 'scene')]
        comments = {'i_statement': "'나'를 주어로 자신의 마음을 직접 말했어요.",
                    'request': '상대가 할 수 있는 행동으로 구체적으로 부탁했어요.',
                    'scene': '평가 대신 실제 있었던 장면을 꺼냈어요.',
                    'listening': '상대의 사정을 먼저 물어봤어요.', 'tone': '관계에 맞는 말투로 이야기를 시작했어요.'}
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
                                 'comment': "'항상'이나 '때문에' 대신 실제 장면을 말하면 상대가 덜 방어적이 될 수 있어요.",
                                 'alternative': '지난번에 있었던 일을 하나 말씀드려도 될까요?'})
        elif user_turns and not any('specific_request' in tags.get(t['turn_id'], []) for t in user_turns):
            last = user_turns[-1]
            improvements.append({'turn_id': last['turn_id'], 'quote': last['text'][:60], 'criterion': 'request',
                                 'comment': '바라는 점을 상대가 할 수 있는 행동 한 가지로 말해 보면 좋아요.',
                                 'alternative': '제가 바라는 걸 한 가지만 부탁드려도 될까요?'})
        turning = next((item for item in data['judgments'] if item['emotion'] != item['emotion_before']), None)
        quote_of = {t['turn_id']: t['text'] for t in user_turns}
        achieved = data['goal_status'] == 'achieved'
        return {
            'goal_comment': '연습에서 목표로 한 부탁을 전했고, 가상 상대가 받아들였어요.' if achieved else
            '이번 연습에서는 가상 상대가 요청을 받아들이는 데까지 가지 않았어요. 목표에 못 닿은 것도 정상적인 연습 결과예요.',
            'strengths': strengths, 'improvements': improvements,
            'turning_point': {'turn_id': turning['turn_id'], 'quote': quote_of[turning['turn_id']][:60],
                              'comment': '이 말 뒤에 상대의 반응이 달라졌어요.'} if turning else
            {'turn_id': '', 'quote': '', 'comment': ''},
            'change': '상황 정리에서 적어 둔 마음을 연습에서 직접 말로 꺼내 봤어요.',
            'next_step': {'kind': 'retry', 'text': '같은 목표로 한 번 더 연습하며 부탁을 한 문장으로 말해 볼 수 있어요.'},
            'coverage': f'{len(user_turns)}번 말해 본 짧은 연습이에요.' if len(user_turns) < 3 else '',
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
