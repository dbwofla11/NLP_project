const $ = id => document.getElementById(id);
const screens = ['prepare', 'practice', 'feedback', 'missions'];
const titles = ['대화 준비', '대화 연습', '대화 피드백', '일상 소통 미션'];
let current = 'prepare';
let situation = '';
let suggestions = null;
let messages = [];
let busy = false;
let prepareVersion = 0;
let conversationVersion = 0;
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
  if (!response.ok) throw new Error(body.error || '요청을 처리하지 못했어요. 다시 시도해 주세요.');
  return body;
}
function modeLabel() { return '예시 응답'; }
function setBusy(button, isBusy, label) { button.disabled = isBusy; button.textContent = isBusy ? '잠시만 기다려 주세요…' : label; }
function showScreen(name, updateHash = true) {
  if (!screens.includes(name)) name = 'prepare';
  current = name;
  const index = screens.indexOf(name);
  screens.forEach(screen => { $('screen-' + screen).hidden = screen !== name; });
  document.querySelectorAll('[data-go]').forEach(button => {
    const active = button.dataset.go === name;
    button.classList.toggle('active', active);
    if (button.closest('nav')) { if (active) button.setAttribute('aria-current', 'page'); else button.removeAttribute('aria-current'); }
  });
  $('screen-title').textContent = titles[index];
  $('header-step').textContent = `0${index + 1} / 04`;
  $('progress-bar').style.width = `${(index + 1) * 25}%`;
  $('back-button').disabled = index === 0;
  if (updateHash && location.hash !== '#' + name) history.replaceState(null, '', '#' + name);
  window.scrollTo({top: 0, behavior: 'smooth'});
}
document.querySelectorAll('[data-go]').forEach(button => button.addEventListener('click', () => showScreen(button.dataset.go)));
$('back-button').addEventListener('click', () => showScreen(screens[Math.max(0, screens.indexOf(current) - 1)]));
window.addEventListener('hashchange', () => showScreen(location.hash.slice(1), false));
$('situation').addEventListener('input', () => {
  prepareVersion++;
  setBusy($('prepare-button'), false, '대화 준비하기 →');
  $('situation-count').textContent = `${$('situation').value.length} / 500`;
});
$('note').addEventListener('input', () => { missionDraftVersion++; $('note-count').textContent = `${$('note').value.length} / 1000`; });
document.querySelectorAll('input[name="mission"]').forEach(input => input.addEventListener('change', () => { missionDraftVersion++; }));
document.querySelectorAll('[data-preset]').forEach(button => button.addEventListener('click', () => {
  $('situation').value = button.dataset.preset;
  $('situation').dispatchEvent(new Event('input'));
  $('situation').focus();
}));
function selectSuggestion(name) {
  if (!suggestions) return;
  const labels = {opening: '추천 첫마디', topic: '추천 대화 주제', followup: '추천 후속 질문'};
  $('suggestion-label').textContent = labels[name];
  $('suggestion-text').textContent = suggestions[name];
  document.querySelectorAll('[data-suggestion]').forEach(button => button.setAttribute('aria-selected', String(button.dataset.suggestion === name)));
}
document.querySelectorAll('[data-suggestion]').forEach(button => button.addEventListener('click', () => selectSuggestion(button.dataset.suggestion)));
$('prepare-button').addEventListener('click', async () => {
  const version = ++prepareVersion;
  const value = $('situation').value.trim();
  $('prepare-error').textContent = '';
  if (!value) { $('prepare-error').textContent = '대화 상황을 입력해 주세요.'; $('situation').focus(); return; }
  setBusy($('prepare-button'), true, '대화 준비하기 →');
  try {
    const data = await api('/api/prepare', {situation: value});
    if (version !== prepareVersion) return;
    conversationVersion++; situation = value; messages = []; busy = false; suggestions = data;
    $('prepare-mode').textContent = modeLabel(data.mode);
    $('prepare-result').hidden = false;
    selectSuggestion('opening');
    $('chat-subtitle').textContent = value; $('practice-help').hidden = true;
    $('message').value = ''; $('message').disabled = false; $('send-button').disabled = false;
    $('feedback-button').disabled = true; $('feedback-button').textContent = '대화 피드백 받기 →';
    $('feedback-empty').hidden = false; $('feedback-result').hidden = true;
    $('practice-error').textContent = ''; renderMessages();
    $('prepare-result').scrollIntoView({behavior: 'smooth', block: 'nearest'});
  } catch (error) { if (version === prepareVersion) $('prepare-error').textContent = error.message; }
  finally { if (version === prepareVersion) setBusy($('prepare-button'), false, '대화 준비하기 →'); }
});
function renderMessages() {
  const list = $('messages'); list.replaceChildren();
  if (!messages.length) {
    const welcome = element('div', 'chat-welcome');
    welcome.append(element('span', '', '✳'), element('strong', '', '첫마디를 건네볼까요?'), element('p', '', '편하게 떠오르는 말을 적어주세요.'));
    list.append(welcome);
  }
  for (const msg of messages) {
    const row = element('div', `message-row ${msg.role}`);
    const label = element('small', 'message-label', msg.role === 'user' ? '나' : '상대');
    const bubble = element('div', 'message-bubble', msg.content);
    if (msg.role === 'assistant' && msg.mode) bubble.append(element('small', 'message-mode', modeLabel(msg.mode)));
    row.append(label, bubble); list.append(row);
  }
  const turns = messages.filter(msg => msg.role === 'user').length;
  $('conversation-count').textContent = `${turns} / 15 회`;
  $('conversation-meter').style.width = `${turns / 15 * 100}%`;
  list.scrollTop = list.scrollHeight;
}
async function sendMessage() {
  if (busy || !situation) return;
  const content = $('message').value.trim(); $('practice-error').textContent = '';
  if (!content) { $('practice-error').textContent = '메시지를 입력해 주세요.'; $('message').focus(); return; }
  if (messages.length >= 29) { $('practice-error').textContent = '이번 연습의 대화 횟수를 모두 사용했어요. 피드백을 확인해 주세요.'; return; }
  const version = conversationVersion;
  const next = [...messages, {role: 'user', content}];
  busy = true; $('send-button').disabled = true; $('feedback-button').disabled = true;
  messages = next; $('message').value = ''; renderMessages();
  try {
    const data = await api('/api/practice', {situation, messages: next.map(({role, content}) => ({role, content}))});
    if (version !== conversationVersion) return;
    messages.push({role: 'assistant', content: data.reply, mode: data.mode}); renderMessages();
  } catch (error) {
    if (version !== conversationVersion) return;
    messages.pop(); $('message').value = content; renderMessages(); $('practice-error').textContent = error.message;
  } finally {
    if (version === conversationVersion) { busy = false; $('send-button').disabled = false; $('feedback-button').disabled = !messages.some(m => m.role === 'user'); }
  }
}
$('send-button').addEventListener('click', sendMessage);
$('message').addEventListener('keydown', event => { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); sendMessage(); } });
$('feedback-button').addEventListener('click', async () => {
  if (busy || !messages.some(m => m.role === 'user')) return;
  const version = conversationVersion;
  busy = true; $('send-button').disabled = true; setBusy($('feedback-button'), true, '대화 피드백 받기 →'); $('practice-error').textContent = '';
  try {
    const data = await api('/api/feedback', {situation, messages: messages.map(({role, content}) => ({role, content}))});
    if (version !== conversationVersion) return;
    $('feedback-mode').textContent = modeLabel(data.mode);
    $('feedback-strength').textContent = data.strength; $('feedback-suggestion').textContent = data.suggestion; $('feedback-retry').textContent = data.retry;
    $('feedback-empty').hidden = true; $('feedback-result').hidden = false; showScreen('feedback');
  } catch (error) { if (version === conversationVersion) $('practice-error').textContent = error.message; }
  finally { if (version === conversationVersion) { busy = false; $('send-button').disabled = false; setBusy($('feedback-button'), false, '대화 피드백 받기 →'); } }
});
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
loadMissions();
