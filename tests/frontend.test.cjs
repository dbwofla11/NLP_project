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
const ids = new Map([...html.matchAll(/\bid="([^"]+)"/g)].map(match => [match[1], new FakeElement(match[1])]));
const go = ['prepare', 'practice', 'feedback', 'missions'].map(name => Object.assign(new FakeElement(), {dataset: {go: name}, isNav: true}));
const tabs = ['opening', 'topic', 'followup'].map(name => Object.assign(new FakeElement(), {dataset: {suggestion: name}}));
const presets = [Object.assign(new FakeElement(), {dataset: {preset: '처음 만난 동기에게 인사하기'}})];
const radios = ['먼저 인사 건네기', '상대에게 질문 하나 건네기'].map(value => Object.assign(new FakeElement(), {value}));
const records = [];
const document = {
  getElementById(id) { assert.ok(ids.has(id), `Missing element: ${id}`); return ids.get(id); },
  createElement() { return new FakeElement(); },
  querySelectorAll(selector) { return ({'[data-go]': go, '[data-suggestion]': tabs, '[data-preset]': presets, 'input[name="mission"]': radios})[selector] || []; },
  querySelector(selector) { if (selector === 'input[name="mission"]:checked') return radios.find(item => item.checked) || null; return null; }
};
const fetch = async (url, options = {}) => {
  const data = options.body ? JSON.parse(options.body) : {};
  let body;
  if (url === '/api/config') body = {storage:'local'};
  else if (url === '/api/prepare') body = {opening:'안녕하세요', topic:'공통 관심사', followup:'어떻게 시작했어요?', mode:'demo'};
  else if (url === '/api/practice') body = {reply:`${data.messages.at(-1).content} 반가워요`, mode:'demo'};
  else if (url === '/api/feedback') body = {strength:'생각을 전했어요', suggestion:'열린 질문을 해보세요', retry:'어땠어요?', mode:'demo'};
  else if (url.startsWith('/api/missions/') && options.method === 'DELETE') { records.splice(0, 1); body = {deleted:true}; }
  else if (url === '/api/missions' && options.method === 'POST') { records.unshift({id:records.length+1, ...data, created_at:'2026-01-01'}); body = {mission: records[0]}; }
  else if (url === '/api/missions') body = {missions:records};
  else throw new Error(`Unexpected endpoint ${url}`);
  return {ok:true, json:async () => body};
};
const location = {hash:''};
const context = {document, fetch, location, history:{replaceState(_a,_b,hash){location.hash=hash;}}, window:{scrollTo(){}, addEventListener(){}, confirm(){return true;}}, Event:class {constructor(type){this.type=type;}}, console};
vm.runInNewContext(script, context);
(async () => {
  const get = id => ids.get(id);
  assert.equal(go[0].attributes['aria-current'], 'page');
  assert.equal(go[0].classList.values.has('active'), true);
  await get('prepare-button').trigger('click');
  assert.match(get('prepare-error').textContent, /입력/);
  await presets[0].trigger('click');
  await get('prepare-button').trigger('click');
  assert.equal(get('prepare-result').hidden, false);
  assert.equal(get('suggestion-text').textContent, '안녕하세요');
  await tabs[2].trigger('click');
  assert.equal(get('suggestion-text').textContent, '어떻게 시작했어요?');
  await go[1].trigger('click');
  assert.equal(get('screen-practice').hidden, false);
  assert.equal(go[1].attributes['aria-current'], 'page');
  assert.equal(go[0].attributes['aria-current'], undefined);
  assert.equal(go[1].classList.values.has('active'), true);
  assert.equal(get('practice-help').hidden, true);
  for (const text of ['안녕하세요', '반가워요']) { get('message').value = text; await get('send-button').trigger('click'); }
  assert.equal(get('conversation-count').textContent, '2 / 15 회');
  assert.equal(get('feedback-button').disabled, false);
  await get('feedback-button').trigger('click');
  assert.equal(get('screen-feedback').hidden, false);
  assert.equal(get('feedback-strength').textContent, '생각을 전했어요');
  await go[3].trigger('click');
  radios[0].checked = true; await radios[0].trigger('change');
  get('note').value = '먼저 인사했어요'; await get('note').trigger('input');
  await get('save-mission').trigger('click');
  assert.equal(records.length, 1);
  assert.equal(records[0].note, '먼저 인사했어요');
  assert.match(get('mission-success').textContent, /기록/);
  assert.equal(get('mission-list').children[0].children[2].textContent, '먼저 인사했어요');
  await get('mission-list').children[0].children[3].trigger('click');
  assert.equal(records.length, 0);
  console.log('PASS: prepare, suggestion tabs, navigation, two practice turns, feedback and mission recording');
})().catch(error => { console.error(error); process.exitCode = 1; });
