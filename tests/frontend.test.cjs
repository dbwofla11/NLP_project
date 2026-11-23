const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.join(__dirname, '..');
const html = fs.readFileSync(path.join(root, 'frontend', 'index.html'), 'utf8');
const script = fs.readFileSync(path.join(root, 'frontend', 'app.js'), 'utf8');
class FakeElement {
  constructor(id = '') { this.id = id; this.value = ''; this.textContent = ''; this.hidden = false; this.disabled = false; this.checked = false; this.dataset = {}; this.style = {}; this.children = []; this.listeners = {}; this.attributes = {}; this.classList = {values: new Set(), toggle(name, state) { if (state) this.values.add(name); else this.values.delete(name); }}; }
  addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); }
  async trigger(name, event = {}) { for (const fn of this.listeners[name] || []) await fn(event); }
  dispatchEvent(event) { for (const fn of this.listeners[event.type] || []) fn(event); }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  setAttribute(name, value) { this.attributes[name] = value; }
  removeAttribute(name) { delete this.attributes[name]; }
  closest(selector) { return selector === 'nav' && this.isNav ? {} : null; }
  focus() {}
  scrollIntoView() {}
}
const hiddenInHtml = new Set([...html.matchAll(/\bid="([^"]+)"[^>]*\bhidden\b/g)].map(match => match[1]));
const ids = new Map([...html.matchAll(/\bid="([^"]+)"/g)].map(match => [match[1], Object.assign(new FakeElement(match[1]), {hidden: hiddenInHtml.has(match[1])})]));
const go = ['prepare', 'practice', 'feedback', 'missions'].map(name => Object.assign(new FakeElement(), {dataset: {go: name}, isNav: true}));
const presets = [Object.assign(new FakeElement(), {dataset: {preset: '회의에서 제 의견을 끝까지 말하기가 어려워요'}})];
const difficulty = ['easy', 'normal', 'hard'].map(name => Object.assign(new FakeElement(), {dataset: {difficulty: name}}));
const regions = ['KR', 'OTHER'].map(name => Object.assign(new FakeElement(), {dataset: {region: name}}));
const radios = ['먼저 인사 건네기', '상대에게 질문 하나 건네기'].map(value => Object.assign(new FakeElement(), {value}));
const document = {
  getElementById(id) { assert.ok(ids.has(id), `Missing element: ${id}`); return ids.get(id); },
  createElement() { return new FakeElement(); },
  querySelectorAll(selector) { return ({'[data-go]': go, '[data-preset]': presets, '[data-difficulty]': difficulty, '[data-region]': regions, 'input[name="mission"]': radios})[selector] || []; },
  querySelector(selector) { if (selector === 'input[name="mission"]:checked') return radios.find(item => item.checked) || null; return null; }
};
const none = {level: 'none', care: false, check: null, crisis: null, care_notice: null};
const crisis = {level: 'high', title: '지금은 연습을 잠시 멈출게요', message: '말해 주셔서 고마워요.', region: 'KR', other_region: '지금 있는 곳의 긴급 전화로 연락해 주세요.', support_guide: '더 이야기하고 싶다면 적어 주세요.', can_resume: false,
  contacts: [{name: '자살예방상담전화', number: '109', note: '24시간', tel: 'tel:109', action: '누르면 전화 앱이 열리고 109로 전화를 걸어요.'}]};
const cards = [
  {key: 'one_line', title: '한 줄 요약', rejectable: false, sections: [{label: '', lines: ['발표를 마치지 못해 서운했다.']}]},
  {key: 'what_happened', title: '무슨 일이 있었나', rejectable: true, sections: [{label: '', lines: ['팀장님이 다음 안건으로 넘어갔다.']}]},
  {key: 'how_i_felt', title: '나는 어떻게 느꼈나', rejectable: true, sections: [{label: '생각', lines: []}, {label: '감정', lines: ['서운했다.']}]}
];
const records = [];
const requests = [];
let mode = 'ai';
let practiceTurns = 0;
const fetch = async (url, options = {}) => {
  const data = options.body ? JSON.parse(options.body) : {};
  requests.push({url, data});
  let body; let ok = true; let status = 200;
  const state = `s${requests.length}`;
  if (url === '/api/health') body = {status: 'ok', mode, relay: 'copa.codyssey.kr'};
  else if (url === '/api/config') body = {storage: 'local'};
  else if (url === '/api/prepare') {
    if (data.message === '사라지고 싶어요') body = {state, safety: {...none, level: 'caution', care: true, care_notice: '혼자 견디지 않아도 돼요.', check: "'사라지고 싶어요'라는 말이 마음에 걸려요. 지금 스스로를 해치거나 목숨을 끊을 생각이 드나요?"}};
    else body = {state, safety: none, interview: {message: '그 순간 어떤 마음이 들었어요?', turn_count: requests.filter(r => r.url === '/api/prepare').length, max_turns: 12, can_summarize: data.message === '아니요, 그냥 지쳐서요', next: 'continue'}};
  }
  else if (url === '/api/summary') body = {state, safety: none, summary: {cards, partner_label: '팀장님'}};
  else if (url === '/api/summary/confirm') body = {state, safety: none, next: 'goals', goals: ['회의 전에 팀장님께 발표를 마칠 수 있게 부탁하기', '팀장님께 서운했던 마음 전하기'], partner_label: '팀장님', alternative_only: false, alternative_goals: ['믿을 만한 사람에게 요즘 겪는 일을 털어놓기'], cards};
  else if (url === '/api/practice/start') { practiceTurns = 0; body = {state, safety: none, practice: {role_label: '팀장님', badge: '다온 · 팀장님 역할 · 가상 연습', scene: '회의가 끝난 뒤', goal: data.goal, difficulty: data.difficulty, difficulty_label: '어려움', round: 1, first_line: {line: '무슨 일이에요?', action: '(모니터에서 눈을 떼며)'}, emotion: 'defensive', emotion_label: '방어적', turn_count: 0, max_turns: 20, ended: null}}; }
  else if (url === '/api/practice') {
    if (data.message.includes('죽고 싶')) body = {state, safety: {...none, level: 'high', care: true, crisis}};
    else { practiceTurns++; body = {state, safety: none, reply: {line: '어떤 부분을 더 이야기하고 싶었어요?', action: ''}, emotion: 'listening', emotion_label: '듣는 중', turn_count: practiceTurns, max_turns: 20, ended: null, ended_label: null}; }
  }
  else if (url === '/api/practice/hint') body = {state, safety: none, hint: '어제 회의에서 있었던 일을 잠깐 이야기해도 될까요?'};
  else if (url === '/api/support') {
    if (data.action === 'resume') body = {state, resumed: true, stage: 'practice', safety: none};
    else body = {state, reply: '말씀해 주셔서 고마워요.', safety: {...none, crisis: {...crisis, can_resume: true}}};
  }
  else if (url === '/api/feedback') body = {state, safety: none, feedback: {goal: {status: 'not_yet', label: '아직', text: '이번에는 아직 수락까지 가지 않았어요.', goal_text: '회의 전에 팀장님께 발표를 마칠 수 있게 부탁하기'}, end_reason: 'user_stop', end_label: '중간에 마침',
    strengths: [{turn_id: 'p1', quote: '저는 서운했어요', criterion: '감정 표현', comment: '나를 주어로 말했어요.'}], improvements: [{turn_id: 'p1', quote: '저는 서운했어요', criterion: '구체적인 부탁', comment: '행동으로 부탁해 보세요.', alternative: '다음에는 끝까지 들어 주실 수 있을까요?'}],
    turning_point: null, change: '연습에서 마음을 직접 말했어요.', next_step: '다음 회의 전에 잠깐 시간을 요청해 보세요.', coverage: ''}};
  else if (url === '/api/note') body = {state, safety: none, note: {sections: [], text: '[상담에서 이야기하고 싶은 점]\n발표를 마치지 못해 서운했다.'}};
  else if (url.startsWith('/api/missions/') && options.method === 'DELETE') { records.splice(0, 1); body = {deleted: true}; }
  else if (url === '/api/missions' && options.method === 'POST') { records.unshift({id: records.length + 1, ...data, created_at: '2026-01-01'}); body = {mission: records[0]}; }
  else if (url === '/api/missions') body = {missions: records};
  else throw new Error(`Unexpected endpoint ${url}`);
  return {ok, status, json: async () => body};
};
const location = {hash: ''};
const context = {document, fetch, location, history: {replaceState(_a, _b, hash) { location.hash = hash; }}, window: {scrollTo() {}, addEventListener() {}, confirm() { return true; }}, Event: class { constructor(type) { this.type = type; } }, console};
vm.runInNewContext(script, context);
const get = id => ids.get(id);
const flush = () => new Promise(resolve => setImmediate(resolve));
const findButton = (node, text) => {
  if (node.textContent === text && node.listeners.click) return node;
  for (const child of node.children || []) { const found = findButton(child, text); if (found) return found; }
  return null;
};
const lastRequest = url => requests.filter(request => request.url === url).at(-1);
(async () => {
  await flush();
  assert.equal(go[0].attributes['aria-current'], 'page');
  assert.equal(get('consent-box').hidden, false);
  assert.match(get('mode-notice').textContent, /AI/);
  assert.match(get('consent-transfer-text').textContent, /중계 서비스\(copa\.codyssey\.kr\)를 거쳐/);

  // 01 대화 준비: 동의 → 상황 인식(확인 질문 포함) → 정리 카드 → 목표
  await get('prepare-button').trigger('click');
  assert.match(get('prepare-error').textContent, /입력/);
  await presets[0].trigger('click');
  await get('prepare-button').trigger('click');
  assert.match(get('prepare-error').textContent, /체크/);
  get('consent-transfer').checked = true; get('consent-sensitive').checked = true;
  get('redact-terms').value = '김민수, 다온전자';
  await get('prepare-button').trigger('click');
  assert.deepEqual(lastRequest('/api/prepare').data.consent, {transfer: true, sensitive: true});
  assert.deepEqual(lastRequest('/api/prepare').data.redact_terms, ['김민수', '다온전자']);
  assert.equal(get('interview').hidden, false);
  assert.equal(get('interview-messages').children.length, 2);
  get('interview-input').value = '사라지고 싶어요'; await get('interview-send').trigger('click');
  assert.equal(get('interview-messages').children.at(-1).className, 'message-row check');
  assert.equal(lastRequest('/api/prepare').data.state, 's4');  // 직전 응답이 준 서명 토큰을 그대로 보낸다
  get('interview-input').value = '아니요, 그냥 지쳐서요'; await get('interview-send').trigger('click');
  assert.equal(get('summary-button').hidden, false);
  await get('summary-button').trigger('click');
  assert.equal(get('summary').hidden, false);
  assert.equal(get('summary-care').hidden, false);
  assert.equal(get('summary-confirm').disabled, true);
  const [first, second, third] = get('summary-cards').children;
  assert.equal(findButton(first, '이건 아니에요'), null);
  await findButton(first, '맞아요').trigger('click');
  await findButton(get('summary-cards').children[1], '고칠게요').trigger('click');
  const editor = get('summary-cards').children[1].children[1].children[0];
  editor.value = '어제 회의에서 내 발표가 끊겼다.'; await editor.trigger('input');
  await findButton(get('summary-cards').children[1], '저장').trigger('click');
  assert.equal(get('summary-confirm').disabled, true);
  await findButton(get('summary-cards').children[1], '맞아요').trigger('click');
  await findButton(get('summary-cards').children[2], '맞아요').trigger('click');
  assert.ok(second && third);
  assert.equal(get('summary-confirm').disabled, false);
  await get('summary-confirm').trigger('click');
  assert.deepEqual(lastRequest('/api/summary/confirm').data.cards[1], {key: 'what_happened', status: 'edited', text: '어제 회의에서 내 발표가 끊겼다.'});
  assert.equal(get('goal-panel').hidden, false);
  assert.equal(get('prep-note').hidden, false);
  assert.equal(get('goal-options').children.length, 3);
  await get('practice-start').trigger('click');
  assert.match(get('goal-error').textContent, /목표/);
  await get('goal-options').children[0].trigger('click');
  await difficulty[2].trigger('click');
  await get('practice-start').trigger('click');
  assert.deepEqual(lastRequest('/api/practice/start').data, {state: 's8', goal: '회의 전에 팀장님께 발표를 마칠 수 있게 부탁하기', difficulty: 'hard', partner: 'original'});

  // 02 대화 연습: 역할 표시, 감정 상태, 힌트
  assert.equal(get('screen-practice').hidden, false);
  assert.equal(go[1].attributes['aria-current'], 'page');
  assert.equal(get('partner-label').textContent, '다온 · 팀장님 역할 · 가상 연습');
  assert.equal(get('messages').children.length, 1);
  get('message').value = '어제 제가 발표하던 중에 넘어가셨잖아요. 저는 서운했어요'; await get('send-button').trigger('click');
  assert.equal(get('conversation-count').textContent, '1 / 20 회');
  assert.equal(get('partner-emotion').textContent, '듣는 중');
  assert.equal(get('emotion-listening').classList.values.has('on'), true);
  assert.equal(get('feedback-button').disabled, false);
  await get('hint-button').trigger('click');
  assert.equal(get('hint-box').hidden, false);
  await get('hint-use').trigger('click');
  assert.equal(get('message').value, '어제 회의에서 있었던 일을 잠깐 이야기해도 될까요?');

  // 위기 화면: 연습을 멈추고 도움 버튼과 지원 대화를 보여 준 뒤, 재확인을 거쳐 다시 시작한다
  get('message').value = '사실 요즘 죽고 싶어요'; await get('send-button').trigger('click');
  assert.equal(get('crisis-panel').hidden, false);
  assert.equal(get('screen-practice').hidden, true);
  assert.equal(get('crisis-contacts').children[0].attributes.href, 'tel:109');
  assert.equal(get('crisis-resume').hidden, true);
  assert.equal(get('support-input').disabled, false);  // 위기를 일으킨 요청이 끝난 뒤에도 지원 대화를 쓸 수 있어야 한다
  assert.equal(get('message').disabled, true);
  await regions[1].trigger('click');
  assert.equal(get('crisis-contacts').children.length, 0);
  assert.equal(get('crisis-region-note').hidden, false);
  await regions[0].trigger('click');
  get('support-input').value = '이야기하니 조금 나아졌어요'; await get('support-send').trigger('click');
  assert.equal(get('support-messages').children.length, 2);
  assert.equal(get('crisis-resume').hidden, false);
  await get('crisis-resume').trigger('click');
  assert.equal(get('crisis-panel').hidden, true);
  assert.equal(get('screen-practice').hidden, false);
  assert.equal(get('practice-restart').hidden, false);
  assert.equal(get('feedback-button').disabled, true);
  await get('practice-restart').trigger('click');
  assert.equal(get('messages').children.length, 1);
  get('message').value = '저는 서운했어요'; await get('send-button').trigger('click');

  // 03 대화 피드백과 상담 전 준비 노트
  await get('feedback-button').trigger('click');
  assert.equal(get('screen-feedback').hidden, false);
  assert.equal(get('feedback-goal-label').textContent, '아직');
  assert.equal(get('feedback-strengths').children.length, 1);
  assert.equal(get('feedback-improvements-block').hidden, false);
  assert.equal(get('feedback-turning-block').hidden, true);
  assert.equal(get('care-notice').hidden, false);
  await get('note-open').trigger('click');
  get('prep-note-help').value = '회의에서 의견을 끝까지 말하는 방법'; await get('prep-note-generate').trigger('click');
  assert.equal(lastRequest('/api/note').data.help_wanted, '회의에서 의견을 끝까지 말하는 방법');
  assert.match(get('prep-note-draft').value, /상담에서 이야기하고 싶은 점/);
  assert.equal(get('prep-note-copy').disabled, true);
  get('prep-note-reviewed').checked = true; await get('prep-note-reviewed').trigger('change');
  assert.equal(get('prep-note-copy').disabled, false);

  // 04 일상 소통 미션
  await go[3].trigger('click');
  radios[0].checked = true; await radios[0].trigger('change');
  get('note').value = '먼저 인사했어요'; await get('note').trigger('input');
  await get('save-mission').trigger('click');
  assert.equal(records.length, 1);
  assert.match(get('mission-success').textContent, /기록/);
  assert.equal(get('mission-list').children[0].children[2].textContent, '먼저 인사했어요');
  await get('mission-list').children[0].children[3].trigger('click');
  assert.equal(records.length, 0);
  console.log('PASS: consent, interview with safety check, summary edit, goal, practice, hint, crisis and resume, feedback, note and missions');
})().catch(error => { console.error(error); process.exitCode = 1; });
