const $ = id => document.getElementById(id);
const screens = ['prepare', 'practice', 'feedback', 'missions'];
const titles = ['대화 준비', '대화 연습', '대화 피드백', '일상 소통 미션'];
let current = 'prepare';
let missionDraftVersion = 0;
const element = (tag, className, value) => {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (value !== undefined) el.textContent = value;
  return el;
};
let configPromise;
let sessionPromise;
const sessionKey = 'daon-demo-session-v1';
async function getConfig() {
  if (!configPromise) {
    configPromise = fetch('/api/config').then(async response => {
      const body = await response.json();
      if (!response.ok) throw new Error(body.error || '저장소 설정을 불러오지 못했어요.');
      $('storage-notice').textContent = body.storage === 'supabase'
        ? '이 브라우저에 연결된 익명 기록입니다. 브라우저 데이터를 지우면 기록에 다시 접근할 수 없어요.'
        : '로컬 시연 모드: 이 컴퓨터의 공용 데이터베이스에 저장됩니다.';
      return body;
    }).catch(error => { configPromise = null; throw error; });
  }
  return configPromise;
}
async function getSession(config, allowCreate = true) {
  if (!allowCreate) {
    try { if (!localStorage.getItem(sessionKey)) return null; }
    catch { throw new Error('저장된 사용자 연결을 읽지 못했어요.'); }
  }
  if (sessionPromise) return sessionPromise;
  sessionPromise = (async () => {
    let saved;
    try { saved = JSON.parse(localStorage.getItem(sessionKey) || 'null'); }
    catch { throw new Error('저장된 사용자 연결을 읽지 못했어요.'); }
    if (saved && saved.access_token && saved.expires_at > Date.now() / 1000 + 60) return saved;
    const refreshing = !!saved;
    if (refreshing && !saved.refresh_token) throw new Error('사용자 연결을 복구할 수 없어요.');
    const endpoint = refreshing ? '/auth/v1/token?grant_type=refresh_token' : '/auth/v1/signup';
    const response = await fetch(config.url + endpoint, {
      method: 'POST',
      headers: {'Content-Type': 'application/json', apikey: config.publishable_key},
      body: JSON.stringify(refreshing ? {refresh_token: saved.refresh_token} : {})
    });
    if (!response.ok) throw new Error('사용자 연결을 만들거나 복구하지 못했어요. 잠시 후 다시 시도해 주세요.');
    const session = await response.json();
    if (!session.access_token || !session.refresh_token) throw new Error('사용자 연결 응답을 확인해 주세요.');
    if (!session.expires_at) session.expires_at = Math.floor(Date.now() / 1000) + (session.expires_in || 3600);
    try { localStorage.setItem(sessionKey, JSON.stringify(session)); }
    catch { throw new Error('브라우저 저장 공간을 사용할 수 없어 기록을 저장할 수 없어요.'); }
    return session;
  })();
  try { return await sessionPromise; } finally { sessionPromise = null; }
}
async function api(path, data, method, allowCreate = true) {
  const headers = {};
  if (path === '/api/missions' || path.startsWith('/api/missions/')) {
    const config = await getConfig();
    if (config.storage === 'supabase') {
      const session = await getSession(config, allowCreate);
      if (!session) return {missions: []};
      headers.Authorization = `Bearer ${session.access_token}`;
    }
  }
  const options = {headers};
  if (method) options.method = method;
  if (data !== undefined) { options.method = 'POST'; headers['Content-Type'] = 'application/json'; options.body = JSON.stringify(data); }
  const response = await fetch(path, options);
  let body;
  try { body = await response.json(); } catch { throw new Error('서버 응답을 읽지 못했어요. 잠시 후 다시 시도해 주세요.'); }
  if (!response.ok) {
    const error = new Error(body.error || '요청을 처리하지 못했어요. 다시 시도해 주세요.');
    error.status = response.status; error.body = body;
    throw error;
  }
  return body;
}
function modeLabel(mode) { return mode === 'ai' ? 'AI 응답' : '예시 응답'; }

// ---- 다온 대화 흐름 상태. 서버가 서명한 세션 토큰(ai.token)은 메모리에만 두고 새로고침하면 사라진다.
const ai = {
  mode: null, token: null, version: 0, busy: false,
  interview: [], turnCount: 0, maxTurns: 12, canSummarize: false,
  summary: null, decisions: {}, summaryConfirmed: false,
  goals: [], alternativeGoals: [], alternativeOnly: false, partnerLabel: '상대', goal: null, partner: 'original', difficulty: 'normal',
  practice: null, crisis: null, region: 'KR', support: [], supportBusy: false, care: false, careNotice: ''
};
const endedMessages = {
  goal_reached: '목표에 도달해서 상대가 대화를 마무리했어요. 피드백을 확인해 보세요.',
  turn_limit: '이번 연습의 대화 횟수를 모두 썼어요. 목표에 못 닿은 것도 정상적인 연습 결과예요.',
  user_stop: '연습을 마쳤어요. 같은 목표로 다시 연습할 수 있어요.',
  safety_stop: '안전 확인으로 연습을 멈췄어요. 준비가 되면 같은 목표로 다시 시작할 수 있어요.'
};
function setBusy(button, isBusy, label) { button.disabled = isBusy; button.textContent = isBusy ? '잠시만 기다려 주세요…' : label; }
function showScreen(name, updateHash = true) {
  if (!screens.includes(name)) name = 'prepare';
  current = name;
  const index = screens.indexOf(name);
  const locked = Boolean(ai.crisis);
  screens.forEach(screen => { $('screen-' + screen).hidden = locked || screen !== name; });
  $('crisis-panel').hidden = !locked;
  document.querySelectorAll('[data-go]').forEach(button => {
    const active = button.dataset.go === name;
    button.classList.toggle('active', active);
    if (button.closest('nav')) { if (active) button.setAttribute('aria-current', 'page'); else button.removeAttribute('aria-current'); }
  });
  $('screen-title').textContent = locked ? '도움 받기' : titles[index];
  $('header-step').textContent = `0${index + 1} / 04`;
  $('progress-bar').style.width = `${(index + 1) * 25}%`;
  $('back-button').disabled = index === 0 || locked;
  if (updateHash && location.hash !== '#' + name) history.replaceState(null, '', '#' + name);
  window.scrollTo({top: 0, behavior: 'smooth'});
}
document.querySelectorAll('[data-go]').forEach(button => button.addEventListener('click', () => showScreen(button.dataset.go)));
$('back-button').addEventListener('click', () => showScreen(screens[Math.max(0, screens.indexOf(current) - 1)]));
window.addEventListener('hashchange', () => showScreen(location.hash.slice(1), false));
function onEnter(id, handler) {
  $(id).addEventListener('keydown', event => { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); handler(); } });
}
function renderThread(listId, items, labels) {
  const list = $(listId); list.replaceChildren();
  for (const item of items) {
    const row = element('div', `message-row ${item.role}`);
    const bubble = element('div', 'message-bubble');
    if (item.action) bubble.append(element('span', 'message-action', `${item.action} `));
    bubble.append(element('span', '', item.text));
    row.append(element('small', 'message-label', labels[item.role] || '다온'), bubble);
    list.append(row);
  }
  list.scrollTop = list.scrollHeight;
}
function showError(id, error) {
  const body = error && error.body;
  if (body && body.state) ai.token = body.state;
  if (body && body.safety && body.safety.crisis) { enterCrisis(body.safety.crisis); return; }
  if (body && body.code === 'session_expired') ai.token = null;
  if (body && body.code === 'alternative_only') { ai.alternativeOnly = true; ai.partner = 'trusted'; ai.goal = null; renderGoals(); }
  $(id).textContent = error.message || '요청을 처리하지 못했어요. 다시 시도해 주세요.';
}
function handleSafety(body, where) {
  const safety = body && body.safety;
  if (!safety) return false;
  if (safety.care) { ai.care = true; ai.careNotice = safety.care_notice || ''; }
  if (safety.crisis) { enterCrisis(safety.crisis); return true; }
  if (safety.check) {
    (where === 'practice' && ai.practice ? ai.practice.turns : ai.interview).push({role: 'check', text: safety.check});
    return true;
  }
  return false;
}
async function loadMode() {
  let mode = 'ai';
  let relay = '';
  try {
    const health = await api('/api/health');
    mode = health.mode === 'demo' ? 'demo' : 'ai';
    relay = health.relay || '';
  } catch { /* 알 수 없으면 동의 안내를 그대로 보여 준다 */ }
  ai.mode = mode;
  if (relay) $('consent-transfer-text').textContent = `답을 만들기 위해 대화 내용이 중계 서비스(${relay})를 거쳐 해외 AI API(OpenAI, 미국)로 전송되는 것을 확인했어요.`;
  $('mode-notice').textContent = mode === 'ai'
    ? 'AI 대화 연습 · 다온은 AI이며 상담사가 아니에요. 상담을 대신하지 않아요.'
    : '시연 버전 · AI가 연결되지 않아 미리 정해 둔 예시로 동작해요. 다온은 상담사가 아니에요.';
  $('consent-box').hidden = mode !== 'ai';
}

// ---- 01 대화 준비: 상황 인식(한 번에 하나씩 묻기) → 상황 정리 카드 → 연습 목표
$('situation').addEventListener('input', () => { $('prepare-error').textContent = ''; $('situation-count').textContent = `${$('situation').value.length} / 500`; });
document.querySelectorAll('[data-preset]').forEach(button => button.addEventListener('click', () => {
  $('situation').value = button.dataset.preset;
  $('situation').dispatchEvent(new Event('input'));
  $('situation').focus();
}));
function redactTerms() { return $('redact-terms').value.split(/[,，]/).map(term => term.trim()).filter(term => term.length >= 2).slice(0, 10); }
function resetFlow() {
  ai.version++;
  Object.assign(ai, {token: null, busy: false, interview: [], turnCount: 0, maxTurns: 12, canSummarize: false, summary: null, decisions: {},
    summaryConfirmed: false, goals: [], alternativeGoals: [], alternativeOnly: false, partnerLabel: '상대', goal: null, partner: 'original',
    practice: null, crisis: null, support: [], supportBusy: false, care: false, careNotice: ''});
  ['interview', 'summary', 'goal-panel', 'prep-note', 'prep-note-result', 'feedback-result', 'hint-box'].forEach(id => { $(id).hidden = true; });
  $('feedback-empty').hidden = false;
  ['interview-error', 'summary-error', 'goal-error', 'practice-error', 'feedback-error', 'prep-note-error'].forEach(id => { $(id).textContent = ''; });
  $('goal-custom').value = ''; $('summary-extra').value = ''; $('prep-note-draft').value = '';
  renderPractice();
}
function renderInterview() {
  renderThread('interview-messages', ai.interview, {user: '나', daon: '다온', check: '다온 · 확인'});
  $('interview-count').textContent = `${ai.turnCount} / ${ai.maxTurns} 회`;
  $('prepare-mode').textContent = modeLabel(ai.mode);
  const closed = Boolean(ai.summary) || !ai.token;
  $('interview-input').disabled = closed || ai.busy;
  $('interview-send').disabled = closed || ai.busy;
  $('interview-skip').disabled = closed || ai.busy;
  $('summary-button').hidden = !ai.canSummarize || closed;
  $('summary-button').disabled = ai.busy;
}
function applyInterview(body) {
  if (body.state) ai.token = body.state;
  if (handleSafety(body, 'interview')) return false;
  const interview = body.interview;
  if (!interview) return false;
  ai.interview.push({role: 'daon', text: interview.message});
  Object.assign(ai, {canSummarize: interview.can_summarize, turnCount: interview.turn_count, maxTurns: interview.max_turns});
  return interview.next === 'summary';
}
$('prepare-button').addEventListener('click', async () => {
  const value = $('situation').value.trim();
  $('prepare-error').textContent = '';
  if (!value) { $('prepare-error').textContent = '대화 상황을 입력해 주세요.'; $('situation').focus(); return; }
  const consent = {transfer: $('consent-transfer').checked, sensitive: $('consent-sensitive').checked};
  if (ai.mode !== 'demo' && !(consent.transfer && consent.sensitive)) { $('prepare-error').textContent = '시작하려면 두 가지 안내를 확인하고 체크해 주세요.'; return; }
  if (ai.interview.length && !window.confirm('새로 시작하면 지금까지 나눈 이야기와 연습이 사라져요. 새로 시작할까요?')) return;
  resetFlow();
  const version = ai.version;
  let goSummary = false;
  ai.busy = true; setBusy($('prepare-button'), true, '대화 준비하기 →');
  ai.interview.push({role: 'user', text: value}); $('interview').hidden = false; renderInterview();
  try {
    const body = await api('/api/prepare', {action: 'answer', message: value, consent, redact_terms: redactTerms()});
    if (version !== ai.version) return;
    goSummary = applyInterview(body);
    $('interview').scrollIntoView({behavior: 'smooth', block: 'nearest'});
  } catch (error) {
    if (version !== ai.version) return;
    ai.interview = []; $('interview').hidden = true; showError('prepare-error', error);
  } finally {
    if (version === ai.version) { ai.busy = false; setBusy($('prepare-button'), false, '대화 준비하기 →'); renderInterview(); }
  }
  if (goSummary && version === ai.version) await requestSummary();
});
async function sendInterview(action) {
  if (ai.busy || !ai.token || ai.summary) return;
  const content = $('interview-input').value.trim();
  $('interview-error').textContent = '';
  if (action === 'answer' && !content) { $('interview-error').textContent = '답을 입력해 주세요.'; $('interview-input').focus(); return; }
  const version = ai.version;
  let goSummary = false;
  ai.busy = true;
  ai.interview.push({role: 'user', text: action === 'answer' ? content : '(이 질문은 건너뛸게요)'});
  if (action === 'answer') $('interview-input').value = '';
  renderInterview();
  try {
    const body = await api('/api/prepare', {state: ai.token, action, message: action === 'answer' ? content : ''});
    if (version !== ai.version) return;
    goSummary = applyInterview(body);
  } catch (error) {
    if (version !== ai.version) return;
    ai.interview.pop(); if (action === 'answer') $('interview-input').value = content;
    showError('interview-error', error);
  } finally {
    if (version === ai.version) { ai.busy = false; renderInterview(); }
  }
  if (goSummary && version === ai.version) await requestSummary();
}
$('interview-send').addEventListener('click', () => sendInterview('answer'));
$('interview-skip').addEventListener('click', () => sendInterview('skip'));
onEnter('interview-input', () => sendInterview('answer'));
async function requestSummary() {
  if (ai.busy || !ai.token) return;
  const version = ai.version;
  ai.busy = true; $('interview-error').textContent = ''; renderInterview();
  try {
    const body = await api('/api/summary', {state: ai.token});
    if (version !== ai.version) return;
    ai.token = body.state;
    if (handleSafety(body, 'interview')) return;
    Object.assign(ai, {summary: body.summary, decisions: {}, partnerLabel: body.summary.partner_label});
    $('summary').hidden = false; renderSummary();
    $('summary').scrollIntoView({behavior: 'smooth', block: 'start'});
  } catch (error) { if (version === ai.version) showError('interview-error', error); }
  finally { if (version === ai.version) { ai.busy = false; renderInterview(); if (ai.summary) renderSummary(); } }
}
$('summary-button').addEventListener('click', requestSummary);
function cardText(card) {
  return card.sections.flatMap(section => section.lines.map(line => section.label ? `${section.label}: ${line}` : line)).join('\n');
}
function renderSummary() {
  const box = $('summary-cards'); box.replaceChildren();
  for (const card of ai.summary.cards) {
    const decision = ai.decisions[card.key] || {status: 'pending'};
    const item = element('div', `summary-card ${decision.status}`);
    item.append(element('strong', 'summary-title', card.title));
    const body = element('div', 'summary-body');
    if (decision.status === 'editing') {
      const area = element('textarea', 'summary-edit');
      area.value = decision.text; area.rows = 3; area.maxLength = 500;
      area.setAttribute('aria-label', `${card.title} 고치기`);
      area.addEventListener('input', () => { decision.text = area.value; });
      body.append(area);
    } else if (decision.status === 'edited' || decision.status === 'edited-ok') {
      body.append(element('p', 'summary-line', decision.text));
    } else if (decision.status === 'rejected') {
      body.append(element('p', 'summary-line muted', card.key === 'unknowns' || card.key === 'other_view'
        ? '이 카드는 빼고 정리할게요.' : '내 이야기와 달라요. 확인을 누르면 이 부분만 다시 여쭤볼게요.'));
    } else {
      let empty = true;
      for (const section of card.sections) {
        if (section.label) body.append(element('small', 'summary-label', section.label));
        if (!section.lines.length && section.label) body.append(element('p', 'summary-line muted', '아직 모름'));
        for (const line of section.lines) { body.append(element('p', 'summary-line', line)); empty = false; }
      }
      if (empty && !card.sections.some(section => section.label)) body.append(element('p', 'summary-line muted', '아직 모름'));
    }
    item.append(body);
    if (!ai.summaryConfirmed) {
      const actions = element('div', 'summary-actions');
      const add = (label, handler, pressed) => {
        const button = element('button', 'chip', label);
        button.type = 'button'; button.setAttribute('aria-pressed', String(Boolean(pressed))); button.disabled = ai.busy;
        button.addEventListener('click', handler); actions.append(button);
      };
      if (decision.status === 'editing') {
        add('저장', () => { const text = (decision.text || '').trim(); if (text) { ai.decisions[card.key] = {status: 'edited', text}; renderSummary(); } });
        add('취소', () => { delete ai.decisions[card.key]; renderSummary(); });
      } else {
        add('맞아요', () => { ai.decisions[card.key] = decision.text ? {status: 'edited-ok', text: decision.text} : {status: 'ok'}; renderSummary(); },
          decision.status === 'ok' || decision.status === 'edited-ok');
        add('고칠게요', () => { ai.decisions[card.key] = {status: 'editing', text: decision.text || cardText(card)}; renderSummary(); });
        if (card.rejectable) add('이건 아니에요', () => { ai.decisions[card.key] = {status: 'rejected'}; renderSummary(); }, decision.status === 'rejected');
      }
      item.append(actions);
    } else {
      item.append(element('small', 'summary-confirmed', '확인됨'));
    }
    box.append(item);
  }
  const done = ai.summary.cards.every(card => ['ok', 'edited-ok', 'rejected'].includes((ai.decisions[card.key] || {}).status));
  $('summary-confirm').disabled = ai.summaryConfirmed || ai.busy || !done;
  $('summary-care').hidden = !ai.care; $('summary-care').textContent = ai.careNotice;
}
$('summary-confirm').addEventListener('click', async () => {
  if (ai.busy || !ai.summary || ai.summaryConfirmed) return;
  const cards = ai.summary.cards.map(card => {
    const decision = ai.decisions[card.key];
    return decision.status === 'edited-ok' ? {key: card.key, status: 'edited', text: decision.text} : {key: card.key, status: decision.status};
  });
  const version = ai.version;
  ai.busy = true; $('summary-error').textContent = ''; setBusy($('summary-confirm'), true, '정리 확인하고 연습 목표 고르기 →');
  try {
    const body = await api('/api/summary/confirm', {state: ai.token, cards, extra: $('summary-extra').value.trim()});
    if (version !== ai.version) return;
    ai.token = body.state;
    if (handleSafety(body, 'interview')) return;
    if (body.next === 'interview') {
      ai.summary = null; ai.decisions = {}; $('summary').hidden = true;
      applyInterview(body);
      $('interview').scrollIntoView({behavior: 'smooth', block: 'nearest'});
      return;
    }
    Object.assign(ai, {summaryConfirmed: true, goals: body.goals, alternativeGoals: body.alternative_goals, alternativeOnly: body.alternative_only,
      partnerLabel: body.partner_label, goal: null, partner: body.alternative_only ? 'trusted' : 'original'});
    ai.summary.cards = body.cards;
    renderGoals(); $('goal-panel').hidden = false; $('prep-note').hidden = false;
    $('goal-panel').scrollIntoView({behavior: 'smooth', block: 'start'});
  } catch (error) { if (version === ai.version) showError('summary-error', error); }
  finally {
    if (version === ai.version) {
      ai.busy = false; setBusy($('summary-confirm'), false, '정리 확인하고 연습 목표 고르기 →');
      renderInterview(); if (ai.summary) renderSummary();
    }
  }
});
function renderGoals() {
  const box = $('goal-options'); box.replaceChildren();
  const options = ai.alternativeOnly
    ? ai.alternativeGoals.map(text => ({text, partner: 'trusted', label: text}))
    : ai.goals.map(text => ({text, partner: 'original', label: text}));
  if (!ai.alternativeOnly && ai.alternativeGoals.length) {
    options.push({text: ai.alternativeGoals[0], partner: 'trusted', label: `${ai.partnerLabel} 대신 믿을 만한 사람에게 털어놓는 연습 하기`});
  }
  for (const option of options) {
    const button = element('button', 'goal-option', option.label);
    button.type = 'button';
    button.setAttribute('aria-pressed', String(ai.goal === option.text && ai.partner === option.partner));
    button.addEventListener('click', () => { ai.goal = option.text; ai.partner = option.partner; $('goal-custom').value = ''; $('goal-error').textContent = ''; renderGoals(); });
    box.append(button);
  }
  $('goal-note').textContent = ai.alternativeOnly
    ? '이야기해 주신 상황에서는 원래 상대 대신, 믿을 만한 사람에게 털어놓는 연습을 할 수 있어요.'
    : `${ai.partnerLabel}에게 말로 할 수 있는 목표를 하나 골라 주세요.`;
}
$('goal-custom').addEventListener('input', () => { if ($('goal-custom').value.trim() && ai.goal) { ai.goal = null; renderGoals(); } });
document.querySelectorAll('[data-difficulty]').forEach(button => button.addEventListener('click', () => {
  ai.difficulty = button.dataset.difficulty;
  document.querySelectorAll('[data-difficulty]').forEach(item => item.setAttribute('aria-pressed', String(item === button)));
}));
async function startPractice(goal, partner, difficulty, errorId) {
  if (ai.busy || !ai.token) return;
  const version = ai.version;
  ai.busy = true; $(errorId).textContent = '';
  setBusy($('practice-start'), true, '이 목표로 대화 연습하기 →');
  try {
    const body = await api('/api/practice/start', {state: ai.token, goal, difficulty, partner});
    if (version !== ai.version) return;
    ai.token = body.state;
    if (handleSafety(body, 'goal')) return;
    const practice = body.practice;
    ai.practice = {...practice, turnCount: 0, turns: [{role: 'partner', text: practice.first_line.line, action: practice.first_line.action}]};
    Object.assign(ai, {goal, partner, difficulty});
    $('hint-box').hidden = true; $('practice-error').textContent = '';
    showScreen('practice');
  } catch (error) { if (version === ai.version) showError(errorId, error); }
  finally {
    if (version === ai.version) { ai.busy = false; setBusy($('practice-start'), false, '이 목표로 대화 연습하기 →'); renderPractice(); }
  }
}
$('practice-start').addEventListener('click', () => {
  const custom = $('goal-custom').value.trim();
  const goal = custom || ai.goal;
  if (!goal) { $('goal-error').textContent = '연습 목표를 하나 고르거나 직접 써 주세요.'; return undefined; }
  return startPractice(goal, custom ? (ai.alternativeOnly ? 'trusted' : 'original') : ai.partner, ai.difficulty, 'goal-error');
});

// ---- 02 대화 연습: 다온이 상황 속 상대 역할을 맡는다. 감정 상태와 종료는 서버가 정한다.
function renderPractice() {
  const practice = ai.practice;
  $('practice-help').hidden = Boolean(practice);
  $('practice-role').hidden = !practice;
  if (!practice) {
    const welcome = element('div', 'chat-welcome');
    welcome.append(element('span', '', '✳'), element('strong', '', '연습할 상대가 기다리고 있어요'), element('p', '', '먼저 대화 준비를 마쳐 주세요.'));
    $('messages').replaceChildren(welcome);
    $('chat-subtitle').textContent = '먼저 대화 상황을 준비해 주세요.';
    $('partner-emotion').textContent = '-';
    ['defensive', 'listening', 'accepting'].forEach(key => $('emotion-' + key).classList.toggle('on', false));
    $('conversation-count').textContent = '0 / 20 회'; $('conversation-meter').style.width = '0%';
    ['message', 'send-button', 'hint-button', 'feedback-button'].forEach(id => { $(id).disabled = true; });
    $('practice-ended').hidden = true; $('practice-restart').hidden = true;
    return;
  }
  $('partner-label').textContent = practice.badge;
  $('practice-scene').textContent = practice.scene ? `장면: ${practice.scene}` : '';
  $('chat-subtitle').textContent = `목표: ${practice.goal} · 난이도 ${practice.difficulty_label}`;
  renderThread('messages', practice.turns, {user: '나', partner: `${practice.role_label} (다온)`, check: '다온 · 확인'});
  $('partner-emotion').textContent = practice.emotion_label;
  ['defensive', 'listening', 'accepting'].forEach(key => $('emotion-' + key).classList.toggle('on', key === practice.emotion));
  $('conversation-count').textContent = `${practice.turnCount} / ${practice.max_turns} 회`;
  $('conversation-meter').style.width = `${practice.turnCount / practice.max_turns * 100}%`;
  const open = !practice.ended && !ai.crisis && !ai.busy;
  ['message', 'send-button', 'hint-button'].forEach(id => { $(id).disabled = !open; });
  $('feedback-button').disabled = ai.busy || !practice.turnCount || practice.ended === 'safety_stop';
  $('practice-ended').hidden = !practice.ended;
  $('practice-ended').textContent = practice.ended ? endedMessages[practice.ended] || '' : '';
  $('practice-restart').hidden = !practice.ended || Boolean(ai.crisis);
}
async function sendMessage() {
  const practice = ai.practice;
  if (ai.busy || !practice || practice.ended || !ai.token) return;
  const content = $('message').value.trim(); $('practice-error').textContent = '';
  if (!content) { $('practice-error').textContent = '메시지를 입력해 주세요.'; $('message').focus(); return; }
  const version = ai.version;
  ai.busy = true;
  practice.turns.push({role: 'user', text: content}); $('message').value = ''; $('hint-box').hidden = true; renderPractice();
  try {
    const body = await api('/api/practice', {state: ai.token, message: content});
    if (version !== ai.version || practice !== ai.practice) return;
    ai.token = body.state;
    if (handleSafety(body, 'practice')) return;
    practice.turns.push({role: 'partner', text: body.reply.line, action: body.reply.action});
    Object.assign(practice, {emotion: body.emotion, emotion_label: body.emotion_label, turnCount: body.turn_count, ended: body.ended});
  } catch (error) {
    if (version !== ai.version || practice !== ai.practice) return;
    practice.turns.pop(); $('message').value = content; showError('practice-error', error);
  } finally {
    if (version === ai.version) { ai.busy = false; renderPractice(); }
  }
}
$('send-button').addEventListener('click', sendMessage);
onEnter('message', sendMessage);
$('hint-button').addEventListener('click', async () => {
  if (ai.busy || !ai.practice || ai.practice.ended) return;
  const version = ai.version;
  ai.busy = true; $('practice-error').textContent = ''; setBusy($('hint-button'), true, '막히면 힌트 받기');
  try {
    const body = await api('/api/practice/hint', {state: ai.token});
    if (version !== ai.version) return;
    ai.token = body.state;
    if (handleSafety(body, 'practice')) return;
    $('hint-text').textContent = body.hint; $('hint-box').hidden = false;
  } catch (error) { if (version === ai.version) showError('practice-error', error); }
  finally { if (version === ai.version) { ai.busy = false; setBusy($('hint-button'), false, '막히면 힌트 받기'); renderPractice(); } }
});
$('hint-use').addEventListener('click', () => { $('message').value = $('hint-text').textContent; $('message').focus(); });
$('practice-restart').addEventListener('click', () => (ai.practice
  ? startPractice(ai.practice.goal, ai.partner, ai.practice.difficulty, 'practice-error') : undefined));

// ---- 03 대화 피드백: 인용은 서버가 원문과 대조한 것만 온다.
function quoteItem(item, withAlternative) {
  const box = element('div', 'quote-item');
  const head = element('div', 'quote-head');
  head.append(element('b', 'turn-badge', item.turn_id));
  if (item.criterion) head.append(element('span', 'criterion', item.criterion));
  box.append(head, element('p', 'quote-text', `“${item.quote}”`));
  if (item.comment) box.append(element('p', 'quote-comment', item.comment));
  if (withAlternative && item.alternative) {
    const alternative = element('p', 'quote-alt');
    alternative.append(element('span', '', '이렇게 말해 볼 수 있어요 '), element('strong', '', item.alternative));
    box.append(alternative);
  }
  return box;
}
function renderFeedback(feedback) {
  $('feedback-mode').textContent = modeLabel(ai.mode);
  $('feedback-goal-label').textContent = feedback.goal.label;
  $('feedback-goal-label').classList.toggle('achieved', feedback.goal.status === 'achieved');
  $('feedback-goal').textContent = feedback.goal.text;
  $('feedback-goal-meta').textContent = `목표: ${feedback.goal.goal_text} · ${feedback.end_label}`;
  const strengths = $('feedback-strengths'); strengths.replaceChildren();
  if (!feedback.strengths.length) strengths.append(element('p', 'muted', '이번 연습에서는 근거로 들 만한 발화가 아직 적어요.'));
  feedback.strengths.forEach(item => strengths.append(quoteItem(item, false)));
  const improvements = $('feedback-improvements'); improvements.replaceChildren();
  feedback.improvements.forEach(item => improvements.append(quoteItem(item, true)));
  $('feedback-improvements-block').hidden = !feedback.improvements.length;
  const turning = $('feedback-turning'); turning.replaceChildren();
  if (feedback.turning_point) turning.append(quoteItem(feedback.turning_point, false));
  $('feedback-turning-block').hidden = !feedback.turning_point;
  $('feedback-change').textContent = feedback.change || '연습을 조금 더 이어 가면 달라진 점을 비교해 볼 수 있어요.';
  $('feedback-next').textContent = feedback.next_step;
  $('feedback-coverage').textContent = feedback.coverage || '';
  $('care-notice').hidden = !ai.care; $('care-notice').textContent = ai.careNotice;
  $('feedback-empty').hidden = true; $('feedback-result').hidden = false;
}
$('feedback-button').addEventListener('click', async () => {
  const practice = ai.practice;
  if (ai.busy || !practice || !practice.turnCount) return;
  const version = ai.version;
  ai.busy = true; $('practice-error').textContent = ''; setBusy($('feedback-button'), true, '대화 피드백 받기 →');
  try {
    const body = await api('/api/feedback', {state: ai.token});
    if (version !== ai.version) return;
    ai.token = body.state;
    if (handleSafety(body, 'practice')) return;
    practice.ended = body.feedback.end_reason;
    renderFeedback(body.feedback); showScreen('feedback');
  } catch (error) { if (version === ai.version) showError('practice-error', error); }
  finally { if (version === ai.version) { ai.busy = false; setBusy($('feedback-button'), false, '대화 피드백 받기 →'); renderPractice(); } }
});
$('retry-practice').addEventListener('click', () => (ai.practice
  ? startPractice(ai.practice.goal, ai.partner, ai.practice.difficulty, 'feedback-error') : undefined));

// ---- 상담 전 준비 노트(선택): 사용자가 검토한 뒤에만 복사하거나 내려받는다.
$('note-open').addEventListener('click', () => { $('prep-note').hidden = false; $('prep-note').scrollIntoView({behavior: 'smooth', block: 'start'}); });
$('prep-note-generate').addEventListener('click', async () => {
  if (ai.busy || !ai.token || !ai.summaryConfirmed) { $('prep-note-error').textContent = '상황 정리를 확인한 뒤 만들 수 있어요.'; return; }
  const version = ai.version;
  ai.busy = true; $('prep-note-error').textContent = ''; $('prep-note-status').textContent = ''; setBusy($('prep-note-generate'), true, '초안 만들기');
  try {
    const body = await api('/api/note', {state: ai.token, help_wanted: $('prep-note-help').value.trim()});
    if (version !== ai.version) return;
    ai.token = body.state;
    if (handleSafety(body, 'note')) return;
    $('prep-note-draft').value = body.note.text;
    $('prep-note-reviewed').checked = false; $('prep-note-copy').disabled = true; $('prep-note-download').disabled = true;
    $('prep-note-result').hidden = false;
  } catch (error) { if (version === ai.version) showError('prep-note-error', error); }
  finally { if (version === ai.version) { ai.busy = false; setBusy($('prep-note-generate'), false, '초안 만들기'); } }
});
$('prep-note-reviewed').addEventListener('change', () => {
  const reviewed = $('prep-note-reviewed').checked;
  $('prep-note-copy').disabled = !reviewed; $('prep-note-download').disabled = !reviewed;
});
$('prep-note-copy').addEventListener('click', async () => {
  try {
    if (typeof navigator === 'undefined' || !navigator.clipboard) throw new Error('clipboard unavailable');
    await navigator.clipboard.writeText($('prep-note-draft').value);
    $('prep-note-status').textContent = '복사했어요. 보여 줄 곳에 붙여 넣어 주세요.';
  } catch { $('prep-note-status').textContent = '복사하지 못했어요. 초안을 직접 선택해 복사해 주세요.'; }
});
$('prep-note-download').addEventListener('click', () => {
  if (typeof Blob === 'undefined' || typeof URL === 'undefined') return;
  const url = URL.createObjectURL(new Blob([$('prep-note-draft').value], {type: 'text/plain;charset=utf-8'}));
  const link = element('a'); link.href = url; link.download = '상담-전-준비-노트.txt';
  document.body.append(link); link.click(); link.remove(); URL.revokeObjectURL(url);
  $('prep-note-status').textContent = '내려받았어요.';
});

// ---- 위기 화면: 검토된 고정 문구와 도움 버튼을 먼저 보여 주고, 원하면 다온의 지원 대화로 이어진다.
function enterCrisis(crisis) {
  ai.crisis = crisis;
  if (ai.practice && !ai.practice.ended) ai.practice.ended = 'safety_stop';
  renderCrisis(); showScreen(current); renderPractice();
}
function renderCrisis() {
  const crisis = ai.crisis;
  if (!crisis) return;
  $('crisis-panel').classList.toggle('urgent', crisis.level === 'urgent');
  $('crisis-title').textContent = crisis.title;
  $('crisis-message').textContent = crisis.message;
  const contacts = $('crisis-contacts'); contacts.replaceChildren();
  if (ai.region === 'KR') {
    for (const contact of crisis.contacts) {
      const link = element('a', 'crisis-call');
      link.setAttribute('href', contact.tel);
      link.append(element('strong', '', `${contact.name} ${contact.number}`), element('small', '', [contact.note, contact.action].filter(Boolean).join(' · ')));
      contacts.append(link);
    }
  }
  $('crisis-region-note').hidden = ai.region === 'KR'; $('crisis-region-note').textContent = crisis.other_region;
  document.querySelectorAll('[data-region]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.region === ai.region)));
  $('support-guide').textContent = crisis.support_guide;
  renderThread('support-messages', ai.support, {user: '나', daon: '다온'});
  // 위기 화면은 위기를 일으킨 요청이 끝나기 전에 열리므로, 지원 대화 요청 상태만 따로 본다.
  $('support-input').disabled = ai.supportBusy; $('support-send').disabled = ai.supportBusy;
  $('crisis-resume').hidden = !crisis.can_resume; $('crisis-resume').disabled = ai.supportBusy;
}
document.querySelectorAll('[data-region]').forEach(button => button.addEventListener('click', () => { ai.region = button.dataset.region; renderCrisis(); }));
async function sendSupport() {
  if (ai.supportBusy || !ai.crisis || !ai.token) return;
  const content = $('support-input').value.trim(); $('support-error').textContent = '';
  if (!content) { $('support-error').textContent = '하고 싶은 말을 적어 주세요.'; return; }
  ai.supportBusy = true; ai.support.push({role: 'user', text: content}); $('support-input').value = ''; renderCrisis();
  try {
    const body = await api('/api/support', {state: ai.token, action: 'message', message: content, region: ai.region});
    ai.token = body.state;
    ai.support.push({role: 'daon', text: body.reply});
    if (body.safety && body.safety.crisis) ai.crisis = body.safety.crisis;
  } catch (error) {
    ai.support.pop(); $('support-input').value = content;
    $('support-error').textContent = error.message || '보내지 못했어요. 다시 시도해 주세요.';
  } finally { ai.supportBusy = false; renderCrisis(); }
}
$('support-send').addEventListener('click', sendSupport);
onEnter('support-input', sendSupport);
$('crisis-resume').addEventListener('click', async () => {
  if (ai.supportBusy || !ai.crisis) return;
  ai.supportBusy = true; $('support-error').textContent = ''; renderCrisis();
  try {
    const body = await api('/api/support', {state: ai.token, action: 'resume'});
    ai.token = body.state;
    if (!body.resumed) return;
    ai.crisis = null; ai.support = [];
    showScreen(body.stage === 'practice' ? 'practice' : body.stage === 'note' ? 'feedback' : 'prepare');
  } catch (error) {
    if (error.body && error.body.safety && error.body.safety.crisis) ai.crisis = error.body.safety.crisis;
    $('support-error').textContent = error.message;
  } finally { ai.supportBusy = false; renderCrisis(); renderInterview(); renderPractice(); }
});

// ---- 04 일상 소통 미션
$('note').addEventListener('input', () => { missionDraftVersion++; $('note-count').textContent = `${$('note').value.length} / 1000`; });
document.querySelectorAll('input[name="mission"]').forEach(input => input.addEventListener('change', () => { missionDraftVersion++; }));
function renderMissions(missions) {
  const list = $('mission-list'); list.replaceChildren();
  if (!missions.length) { list.append(element('div', 'list-empty', '아직 기록이 없어요. 첫 번째 작은 걸음을 남겨보세요.')); return; }
  for (const mission of missions) {
    const item = element('div', 'history-item');
    item.append(element('strong', '', mission.mission), element('time', '', String(mission.created_at).slice(0, 10)), element('p', '', mission.note));
    const remove = element('button', 'delete-mission', '기록 삭제');
    remove.type = 'button';
    remove.setAttribute('aria-label', `${mission.mission} 기록 삭제`);
    remove.addEventListener('click', async () => {
      if (!window.confirm('이 기록을 삭제할까요? 삭제 후에는 복구할 수 없어요.')) return;
      remove.disabled = true; $('mission-error').textContent = ''; $('mission-success').textContent = '';
      try { await api(`/api/missions/${encodeURIComponent(mission.id)}`, undefined, 'DELETE'); await loadMissions(); $('mission-success').textContent = '기록을 삭제했어요.'; }
      catch (error) { $('mission-error').textContent = error.message; }
      finally { remove.disabled = false; }
    });
    item.append(remove);
    list.append(item);
  }
}
async function loadMissions() {
  try { const data = await api('/api/missions', undefined, undefined, false); renderMissions(data.missions); }
  catch (error) { $('mission-list').replaceChildren(element('div', 'list-empty', `기록을 불러오지 못했어요. ${error.message}`)); }
}
$('save-mission').addEventListener('click', async () => {
  const selected = document.querySelector('input[name="mission"]:checked');
  const note = $('note').value.trim(); $('mission-error').textContent = ''; $('mission-success').textContent = '';
  if (!selected) { $('mission-error').textContent = '미션을 선택해 주세요.'; return; }
  if (!note) { $('mission-error').textContent = '경험을 한 문장 이상 기록해 주세요.'; $('note').focus(); return; }
  const version = missionDraftVersion;
  setBusy($('save-mission'), true, '나의 경험 기록하기 →');
  try {
    await api('/api/missions', {mission: selected.value, note});
    if (version === missionDraftVersion) { $('note').value = ''; $('note').dispatchEvent(new Event('input')); selected.checked = false; }
    $('mission-success').textContent = '오늘의 작은 걸음을 기록했어요.';
    await loadMissions();
  } catch (error) { $('mission-error').textContent = error.message; }
  finally { setBusy($('save-mission'), false, '나의 경험 기록하기 →'); }
});
showScreen(location.hash.slice(1) || 'prepare', false);
renderPractice();
loadMode();
loadMissions();
