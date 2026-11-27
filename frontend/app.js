'use strict';
const app=document.getElementById('app');
const steps=['clarification','summary','practice','reflection','feedback'];
const journey = ['concern', ...steps];
// 화면 문구는 i18n.js의 t()로 지금 화면 언어(한국어·영어)에 맞춰 그린다.
const summaryKeys=['event','feelings','unknowns','wishes'];
const summaryLabels=()=>Object.fromEntries(summaryKeys.map(key=>[key,t('summary.'+key)]));
const guideScreens=['concern','clarification'];
function guide(){return guideScreens.includes(screen)?`<aside class="guide" aria-label="${t('guide.label')}"><div class="guide-avatar"><img src="/image.png" alt=""></div><div class="guide-bubble"><span class="guide-label">${t('coach')}</span><p>${t('guide.'+screen)}</p></div></aside>`:'';}
// 지구본 모양 언어 아이콘(로그인 화면의 언어 버튼과 마이페이지의 언어 설정)
const globeIcon='<svg class="globe-icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18M4.8 7.5h14.4M4.8 16.5h14.4"/></svg>';
let screen='login',account=null,active=null,sessions=[],config={},drafts={},forms={},concern='',errorMessage='',busy=false,menuOpen=false,languageOpen=false;
// 언어 설정: 계정 저장이 실패하면 고른 언어를 남겨 다시 시도한다(languagePending). 저장되면 확인 카드를 보여 준다.
let languagePending=null,languageNotice=false;
// 상담 신청(나의 대화 카드 또는 하단 탭에서 진입)과 상담사 화면. 서버 데이터는 화면에 들어올 때 새로 받는다.
const freshCounseling=()=>({centers:[],center:null,eligible:[],preselect:null,selected:null,preferred:i18n.lang(),applyKey:null,applied:null});
let counseling=freshCounseling(),admin=null,adminFilter='ALL',adminApplications=[],adminDetail=null;
const adminScreens=['admin-login','admin-list','admin-detail'];
let trail=[],saveTimer,autoSavePaused=false,saveNote='',queue=Promise.resolve(),creationKey=null;
// AI 연결: 시작 전 동의, 위기 화면의 지원 대화, 연습 목표 고르기는 화면에만 두는 입력이다.
const freshConsent=()=>({transfer:false,sensitive:false,redact:''});
const freshChoice=()=>({goal:null,partner:'original',custom:'',difficulty:'normal'});
let consentDraft=freshConsent(),supportDraft='',practiceChoice=freshChoice(),restartPractice=false,errorCrisis=null,focusAfterRender=null;
const uncertainRequests=new Map();
const escape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const key=()=>crypto.randomUUID();
const button=(action,label,cls='',attrs='')=>`<button type="button" class="${cls}" data-action="${action}" ${attrs}>${label}</button>`;
const go=(target,label,cls='')=>`<button type="button" class="${cls}" data-go="${target}">${label}</button>`;
const input=(id,label,type='text',value='',placeholder='',autocomplete='off')=>`<label class="field" for="${id}">${label}<input id="${id}" name="${id}" type="${type}" value="${escape(forms[screen]?.[id]??value)}" placeholder="${escape(placeholder)}" autocomplete="${autocomplete}" required></label>`;
const mode=()=>config.aiMode==='ai'?t('mode.ai'):t('mode.demo');
function serialize(fn){const pending=queue.then(fn);queue=pending.catch(()=>{});return pending;}
async function api(path,data,method='POST',requestKey){
  const options={method:data===undefined?'GET':method,credentials:'same-origin',headers:{'X-Daon-Request':'1','X-Daon-Language':i18n.lang()}};
  if(data!==undefined){options.headers['Content-Type']='application/json';options.body=JSON.stringify(data);}
  if(requestKey)options.headers['Idempotency-Key']=requestKey;
  let response;
  try{response=await fetch('/api/v1'+path,options);}catch{const error=new Error(t('error.network'));error.uncertain=true;throw error;}
  const result=await response.json();
  if(!response.ok){const error=new Error(result.error?.message||t('error.request'));error.code=result.error?.code;error.crisis=result.error?.crisis||null;
    if(result.data?.sessionId){active=result.data;error.saved=true;}
    if(response.status===401&&path.startsWith('/admin/')){if(path!=='/admin/auth/login'){admin=null;screen='admin-login';}}
    else if(response.status===401&&account){account=null;active=null;drafts={};screen='login';trail=[];}
    throw error;
  }
  return result.data;
}
// 2026.11.24 / Nov 24, 2026
function formatDate(value){const date=new Date(value);if(Number.isNaN(date.getTime()))return '';
  return i18n.lang()==='en'?date.toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'}):`${date.getFullYear()}.${String(date.getMonth()+1).padStart(2,'0')}.${String(date.getDate()).padStart(2,'0')}`;}
async function loadCounseling(){
  const [centers,eligible]=await Promise.all([api('/counseling-centers'),api('/me/counseling/eligible-conversations')]);
  counseling={...counseling,centers,eligible};
  if(!eligible.some(item=>item.sessionId===counseling.preselect))counseling.preselect=null;
}
async function loadAdminList(){adminApplications=await api('/admin/counseling/applications'+(adminFilter==='ALL'?'':`?status=${adminFilter}`));}
// 계정에 저장된 앱 언어를 적용한다(로그인·회원가입·앱 시작). 다른 기기에서 바꾼 언어도 따른다.
function useAccountLanguage(){if(account?.appLanguage&&account.appLanguage!==i18n.lang())i18n.set(account.appLanguage);}
function route(){history.replaceState(null,'',active && (steps.includes(screen)||['transcript','report'].includes(screen))?`#session/${active.sessionId}/${screen}`:`#${screen}`);}
function setActive(value,restoreDrafts=false){if(value?.sessionId!==active?.sessionId){restartPractice=false;practiceChoice=freshChoice();supportDraft='';}active=value;if(restoreDrafts){drafts=structuredClone(value.drafts||{});autoSavePaused=false;}updateSaveStatus();}
function updateSaveStatus(){const node=document.getElementById('save-status');if(node&&steps.includes(screen))node.innerHTML=escape(saveNote||(active?t('save.last',{time:new Date(active.updatedAt).toLocaleTimeString(i18n.locale())}):''))+(autoSavePaused?button('save-draft',t('save.retry'),'small'):'');}
async function mutation(action,data={},method='POST'){
  const path=`/sessions/${active.sessionId}/${action}`,identity=path+JSON.stringify(data);
  const request=uncertainRequests.get(identity)||{key:key(),payload:{...data,expectedVersion:active.version}};
  uncertainRequests.set(identity,request);
  try{const result=await api(path,request.payload,method,request.key);uncertainRequests.delete(identity);setActive(result);return result;}
  catch(error){if(!error.uncertain)uncertainRequests.delete(identity);throw error;}
}
async function command(action,data={},method='POST'){
  return serialize(()=>mutation(action,data,method));
}
async function saveDraft(explicit=false){
  clearTimeout(saveTimer);if(!active||active.status==='completed'||!steps.includes(screen))return;if(autoSavePaused&&!explicit)return;
  const step=screen,draft=structuredClone(drafts[step]||{}),sessionId=active.sessionId;
  return serialize(async()=>{if(active?.sessionId!==sessionId)return;if(active.currentStep===step&&JSON.stringify(active.drafts[step]||{})===JSON.stringify(draft))return;
    saveNote=t('save.saving');updateSaveStatus();
    try{await mutation('state',{step,draft},'PATCH');saveNote='';autoSavePaused=false;updateSaveStatus();}
    catch(error){autoSavePaused=true;saveNote=t('save.failed');updateSaveStatus();throw error;}
  });
}
async function navigate(target,remember=true){
  if(target===screen)return;await saveDraft(true);const previous=screen;
  if(active&&active.status!=='completed'&&steps.includes(target)){
    if(target==='practice'&&active.practice.finished)await command('practice/start');
    if(active.currentStep!==target)await command('state',{step:target,draft:drafts[target]||{}},'PATCH');
  }
  if(target==='home')sessions=await api('/sessions');
  if(target==='counseling')await loadCounseling();
  if(target==='admin-list')await loadAdminList();  // 목록으로 돌아오면 고른 필터로 다시 조회한다
  if(remember)trail.push(previous);
  if(previous==='language'){languagePending=null;languageNotice=false;}  // 저장하지 못한 선택은 나가면 취소한다
  screen=target;menuOpen=false;errorMessage='';errorCrisis=null;route();render();window.scrollTo(0,0);
}
function renderMessages(messages){
  if(!messages.length)return `<div class="empty">${t('messages.empty')}</div>`;
  const role = ['practice','transcript'].includes(screen) ? active?.ai?.practice?.roleLabel : '';
  const assistantLabel = message => message.kind === 'safety_check' ? t('label.check')
    : screen === 'clarification' ? t('label.clarifier') : role ? t('label.role', {role:role.charAt(0).toUpperCase() + role.slice(1)}) : t('label.daon');
  return `<div class="messages">${messages.map((message, index) => {
    const assistant = message.role === 'assistant';
    return `<div class="message-row ${message.role}">
      ${assistant ? `<div class="message-avatar">${screen === 'practice' && index === messages.length - 1 ? speakingCharacter.sprite() : '<img src="/image.png" alt="">'}</div>` : ''}
      <div class="message-body">
        <span class="message-label">${assistant ? escape(assistantLabel(message)) : t('label.me')}</span>
        ${message.action ? `<span class="message-action">${escape(message.action)}</span>` : ''}
        <div class="bubble">${escape(message.content)}</div>
        ${message.mode === 'demo' ? `<span class="hint">${t('label.sample')}</span>` : ''}
      </div>
    </div>`;
  }).join('')}</div>`;
}
function summaryValues(){return drafts.summary||active.summary||active.summaryCandidate||{};}
const consentGiven=()=>consentDraft.transfer&&consentDraft.sensitive;
const splitTerms=value=>value.split(/[,，]/).map(term=>term.trim()).filter(term=>term.length>=2).slice(0,10);
const consentPayload=()=>({consent:{transfer:consentDraft.transfer,sensitive:consentDraft.sensitive},redactTerms:splitTerms(consentDraft.redact)});
function consentBox(relay){
  const transfer=relay?t('consent.transferRelay',{relay:escape(relay)}):t('consent.transfer');
  return `<fieldset class="consent-box"><legend>${t('consent.legend')}</legend>
    <label class="check-row"><input type="checkbox" id="consent-transfer" ${consentDraft.transfer?'checked':''}><span>${transfer} <b>${t('consent.required')}</b></span></label>
    <label class="check-row"><input type="checkbox" id="consent-sensitive" ${consentDraft.sensitive?'checked':''}><span>${t('consent.sensitive')} <b>${t('consent.required')}</b></span></label>
    <label class="field" for="redact-terms"><span>${t('consent.redact')} <small class="hint">${t('consent.optional')}</small></span><input id="redact-terms" type="text" maxlength="200" value="${escape(consentDraft.redact)}" placeholder="${escape(t('consent.redactExample'))}"></label>
    <p class="hint">${t('consent.hint')}</p>
  </fieldset>`;
}
function sessionConsent(session){
  if(!session?.ai?.consent?.required)return '';
  return `<div class="panel consent-panel"><p>${t('consent.switched')}</p>${consentBox(session.ai.consent.relay)}${button('consent-give',t('consent.agree'),'primary',consentGiven()?'':'disabled')}</div>`;
}
function crisisCard(crisis){
  return `<section class="crisis-panel${crisis.level==='urgent'?' urgent':''}" role="alert" aria-labelledby="crisis-title">
    <h2 id="crisis-title">${escape(crisis.title)}</h2>
    <p>${escape(crisis.message)}</p>
    <div class="crisis-contacts">${crisis.contacts.map(contact=>`<a class="crisis-call" href="${escape(contact.tel)}" aria-label="${escape(contact.action)}"><strong>${escape(contact.name)} ${escape(contact.number)}</strong>${contact.note?`<small>${escape(contact.note)}</small>`:''}</a>`).join('')}</div>
    <p class="hint">${escape(crisis.otherRegion)}</p>
  </section>`;
}
function crisisContent(session){
  const crisis=session.ai.safety.crisis,log=session.ai.support||[];
  return `${crisisCard(crisis)}
    ${sessionConsent(session)}
    <section class="support-chat" aria-label="${t('support.label')}">
      <p class="hint">${escape(crisis.supportGuide)}</p>
      ${log.length?`<div class="messages">${log.map(item=>`<div class="message-row ${item.speaker==='user'?'user':'assistant'}"><div class="message-body"><span class="message-label">${item.speaker==='user'?t('label.me'):t('label.daonPlain')}</span><div class="bubble">${escape(item.text)}</div></div></div>`).join('')}</div>`:''}
      <div class="composer"><textarea id="support" rows="1" aria-label="${t('support.input')}" placeholder="${escape(t('support.placeholder'))}">${escape(supportDraft)}</textarea>${button('support',t('common.send'),'primary',supportDraft.trim()?'':'disabled')}</div>
    </section>
    ${crisis.canResume?button('support-resume',t('support.resume'),'secondary'):''}`;
}
const careNotice=session=>session.ai?.safety?.careNotice?`<p class="care-notice" role="note">${escape(session.ai.safety.careNotice)}</p>`:'';
function sessionCard(session, featured = false) {
  const completed = session.status === 'completed';
  const reportOnly = completed && session.currentStep === 'report';
  const savedReport = session.counseling?.report;
  const progressComplete = completed || Boolean(savedReport);
  const report = completed && savedReport, application = completed && session.counseling?.application;
  const sessionAttribute = `data-session="${escape(session.sessionId)}"`;
  const preview = session.initialConcern?.trim();
  const index = progressComplete ? journey.length - 1 : journey.indexOf(session.currentStep);
  const stage = reportOnly ? t('card.practiceSkipped')
    : savedReport && !completed ? t('screen.report') : t('stages')[index];
  const stageLabel = index >= 0 ? `${index + 1}/${journey.length} · ${stage}` : t('card.stageUnknown');
  return `<article data-card-id="${escape(session.sessionId)}" class="card session-card${featured ? ' featured-session' : ''}">
    <div class="card-heading">
      <h3 class="session-title">${escape(session.title)}</h3>
      <span class="badge${completed ? ' done' : ''}">${completed ? t('card.done') : t('card.inProgress')}</span>
    </div>
    <div class="stage-progress"><span>${escape(stageLabel)}</span>
      <div class="stage-track" aria-hidden="true">${journey.map((_, i) => `<i class="${progressComplete || i < index ? 'passed' : i === index ? 'current' : ''}"></i>`).join('')}</div>
    </div>
    ${!featured && preview && preview !== session.title.trim() ? `<p class="hint session-preview">${escape(preview)}</p>` : ''}
    ${application ? `<p class="card-status">${escape(t('card.applied', {center: application.centerName}))}<br>${escape(t('card.appliedOn', {date: formatDate(application.submittedAt)}))}</p>`
      : report ? `<p class="card-status">${t('card.reportReady')}</p>` : ''}
    <div class="session-actions${report ? ' stacked' : ''}">
      ${report && !application ? button('apply-card', t('card.apply'), 'primary', sessionAttribute) : ''}
      ${reportOnly ? '' : button('open', completed ? t('card.view') : t('card.continue'), featured || report ? 'secondary' : 'small secondary', sessionAttribute)}
      ${completed ? button('report', report ? t('card.viewReport') : t('card.report'), report || reportOnly ? 'secondary' : 'small text', sessionAttribute) : ''}
      ${button('delete-session',t('card.delete'),'small text delete-session',sessionAttribute)}
    </div>
  </article>`;
}

function homeContent() {
  const latest = sessions.find(session => session.status === 'in_progress');
  const history = sessions.filter(session => session !== latest);
  return `<div class="home-hero">
      <div class="home-hero-copy">
        <h2>${t('home.title')}</h2>
        <p>${t('home.copy')}</p>
      </div>
      <img src="${speakingCharacter.still}" alt="" width="448" height="448">
      ${button('new',t('home.new'),'primary')}
    </div>
    ${latest ? `<div class="home-group"><h2>${t('home.continue')}</h2>${sessionCard(latest, true)}</div>` : ''}
    <div class="home-group">
      <h2>${t('home.history')}</h2>
      ${history.length ? `<div class="session-list">${history.map(session => sessionCard(session)).join('')}</div>`
        : `<div class="empty">${latest ? t('home.noHistory') : t('home.empty')}</div>`}
    </div>`;
}

function authContent(signup) {
  return `<div class="auth-welcome">
    <div>
      <span class="auth-brand">${t('auth.brand')}</span>
      <h2>${signup ? t('auth.signupTitle') : t('auth.loginTitle')}</h2>
      <p>${signup ? t('auth.signupCopy') : t('auth.loginCopy')}</p>
    </div>
    <img src="${speakingCharacter.still}" alt="" width="448" height="448">
  </div>
  <form id="auth-form">
    ${signup ? input('name',t('field.name'),'text','',t('field.namePlaceholder'),'name') : ''}
    ${input('email',t('field.email'),'email','',t('field.emailPlaceholder'),'email')}
    ${input('password',t('field.password'),'password','',signup ? t('field.passwordNew',{n:config.passwordMinLength || 8}) : t('field.passwordPlaceholder'), signup ? 'new-password' : 'current-password')}
    ${signup ? input('passwordConfirmation',t('field.passwordConfirm'),'password','',t('field.passwordConfirmPlaceholder'),'new-password') : ''}
  </form>
  <div class="actions auth-actions">
    <button type="submit" form="auth-form" class="primary">${signup ? t('auth.signup') : t('auth.login')}</button>
    ${go(signup ? 'login' : 'signup',signup ? t('auth.toLogin') : t('auth.toSignup'),'text')}
    ${signup ? '' : go('admin-login', t('admin.entry'), 'text admin-entry')}
  </div>`;
}

// 하단 메뉴: 나의 대화 · 상담 신청 · 마이페이지(Figma 교수님 피드백 목업의 아이콘)
function mainTabs() {
  return `<nav class="main-tabs" aria-label="${t('tabs.label')}">${[['home', 'go', 'chat'], ['counseling', 'action', 'counseling'], ['me', 'go', 'person']]
    .map(([target, kind, icon]) => `<button type="button" ${kind === 'go' ? `data-go="${target}"` : 'data-action="open-counseling"'}${screen === target ? ' aria-current="page"' : ''}>
      <img class="tab-icon" src="/icons/tab-${icon}.svg" width="20" height="20" alt=""><span>${t('tabs.' + (target === 'counseling' ? 'counseling' : target))}</span>
    </button>`).join('')}</nav>`;
}
function clarificationContent(session, alerts, saveStatus, modeBadge) {
  const { messages, answeredQuestionCount: count } = session.clarification;
  const lastMessage = messages.at(-1);
  const needsQuestion = !lastMessage || lastMessage.role === 'user';
  const answer = drafts.clarification?.answer || '';

  return `<div class="clarification-log" role="region" aria-label="${t('clarify.log')}" tabindex="0"
      data-session="${escape(session.sessionId)}" data-last-message="${escape(lastMessage?.id)}">
      <div class="panel situation-panel"><h2 class="session-title">${escape(session.title)}</h2></div>
      ${guide()}
      ${careNotice(session)}
      ${modeBadge}
      ${renderMessages(messages)}
      ${lastMessage?.kind === 'summary_offer' && count >= 3 ? `<div class="offer-actions">${button('summarize',t('clarify.yes'),'small secondary')}<p class="hint">${t('clarify.more')}</p></div>` : ''}
      ${alerts}
      ${needsQuestion ? button('question',messages.length ? t('clarify.next') : t('clarify.first'),'secondary') : ''}
      ${session.summary || session.summaryCandidate ? go('summary',t('clarify.viewSummary'),'secondary') : ''}
    </div>
    <div class="clarification-dock" role="group" aria-label="${t('clarify.dock')}">
      ${saveStatus}
      <div class="clarification-tools">
        <p class="count"><strong>${t('clarify.count',{count})}</strong>${count < 3 ? `<br>${t('clarify.min')}` : ''}</p>
        ${button('summarize',t('clarify.summarize'),'primary',count < 3 ? 'disabled' : '')}
      </div>
      <div class="composer">
        <textarea id="answer" aria-label="${t('clarify.answer')}" rows="1" placeholder="${escape(t('clarify.placeholder'))}" ${needsQuestion ? 'disabled' : ''}>${escape(answer)}</textarea>
        ${button('answer','↑','',`${needsQuestion || !answer.trim() ? 'disabled ' : ''}aria-label="${t('clarify.send')}"`)}
      </div>
    </div>`;
}

function feedbackContent(session, alerts, saveStatus, modeBadge) {
  return `<div class="feedback-content" role="region" aria-label="${escape(t('feedback.region'))}" tabindex="0">
      ${alerts}
      <div id="feedback-coach"></div>
      <p class="hint feedback-note">${t('feedback.note')}</p>
      ${modeBadge}
      ${saveStatus}
    </div>
    <div class="feedback-dock">
      <div class="coach-topics" role="group" aria-label="${t('feedback.topics')}" hidden></div>
      <div class="feedback-actions">
        ${go('transcript',t('feedback.transcript'))}
        ${session.status === 'completed' ? go('home',t('common.home'),'primary') : button('complete',t('feedback.complete'),'primary')}
      </div>
    </div>`;
}

const practiceGoal = () => practiceChoice.custom.trim() || practiceChoice.goal;

function practiceSetupContent(session, alerts, saveStatus, modeBadge) {
  const setup = session.ai?.setup, previous = session.ai?.practice;
  let body = `<div class="panel"><p>${t('setup.intro')}</p>${button('goals',t('setup.suggest'),'secondary')}</div>`;
  if (setup) {
    const options = setup.alternativeOnly
      ? setup.alternativeGoals.map(text => ({text, partner:'trusted', label:text}))
      : [...setup.goals.map(text => ({text, partner:'original', label:text})),
        {text:setup.alternativeGoals[0], partner:'trusted', label:t('setup.trustedOption', {partner:setup.partnerLabel})}];
    const note = setup.alternativeOnly ? t('setup.alternativeNote') : t('setup.note', {partner:setup.partnerLabel});
    const chosen = option => !practiceChoice.custom.trim() && practiceChoice.goal === option.text && practiceChoice.partner === option.partner;
    body = `<section class="setup-card" aria-labelledby="setup-title">
      <h2 id="setup-title">${t('setup.title')}</h2>
      <p class="hint">${escape(note)}</p>
      <div class="goal-options" role="group" aria-label="${t('setup.goals')}">${options.map(option =>
        `<button type="button" class="goal-option" data-action="pick-goal" data-goal="${escape(option.text)}" data-partner="${option.partner}" aria-pressed="${chosen(option)}">${escape(option.label)}</button>`).join('')}</div>
      <label class="field" for="goal-custom">${t('setup.custom')}<textarea id="goal-custom" rows="2" maxlength="${i18n.lang() === 'ko' ? 100 : 200}" placeholder="${escape(t('setup.customExample'))}">${escape(practiceChoice.custom)}</textarea></label>
      <div class="difficulty"><span id="difficulty-label">${t('setup.difficulty')}</span><div class="chips" role="group" aria-labelledby="difficulty-label">${['easy','normal','hard'].map(value => [value, t('difficulty.' + value)]).map(([value, label]) =>
        `<button type="button" class="chip" data-action="pick-difficulty" data-difficulty="${value}" aria-pressed="${practiceChoice.difficulty === value}">${label}</button>`).join('')}</div></div>
    </section>`;
  }
  return `<div class="clarification-log practice-log practice-setup" role="region" aria-label="${t('setup.region')}" tabindex="0"
      data-session="${escape(session.sessionId)}" data-last-message="setup">
      <details class="panel practice-situation"><summary>${t('practice.situation')}</summary><p>${escape(session.practice.summarySnapshot?.event || session.title)}</p></details>
      ${previous?.ended ? `<p class="hint">${escape(t('setup.last', {label:previous.endedLabel || ''}))}</p>` : ''}
      ${modeBadge}
      ${body}
      ${alerts}
    </div>
    <div class="clarification-dock practice-controls">
      ${saveStatus}
      ${setup ? button('practice-setup', previous ? t('setup.again') : t('setup.start'), 'primary', practiceGoal() ? '' : 'disabled') : ''}
    </div>`;
}

function practiceContent(session, draft, alerts, saveStatus, modeBadge) {
  const practice = session.ai?.practice;
  // 목표를 고르기 전, 요약이 바뀐 뒤, 안전 확인으로 멈춘 뒤에는 연습 준비부터 한다.
  if (!practice || restartPractice || practice.ended === 'safety_stop') return practiceSetupContent(session, alerts, saveStatus, modeBadge);
  const messages = session.practice.messages;
  const awaitingReply = messages.at(-1)?.role === 'user';
  const closed = Boolean(practice.ended);
  return `<div class="clarification-log practice-log" role="region" aria-label="${escape(t('practice.region', {role:practice.roleLabel}))}" tabindex="0"
      data-session="${escape(session.sessionId)}" data-last-message="${escape(messages.at(-1)?.id)}">
      <details class="panel practice-situation"><summary>${t('practice.situation')} · ${escape(practice.goal)}</summary><p>${escape(practice.scene)}</p><p>${escape(session.practice.summarySnapshot?.event || session.title)}</p></details>
      <div class="practice-meta"><span class="role-badge">${escape(practice.badge)}</span><span>${t('practice.partner')} · ${escape(practice.emotionLabel)}</span><span>${t('practice.turns', {count:practice.turnCount, max:practice.maxTurns})} · ${escape(practice.difficultyLabel)}</span></div>
      ${careNotice(session)}
      ${modeBadge}
      ${renderMessages(messages)}
      ${awaitingReply ? button('reply',t('practice.retry'),'small secondary practice-retry') : ''}
      ${closed ? `<div class="panel practice-ended"><p>${escape(practice.endedLabel)} · ${t('practice.ended')}</p>${button('practice-restart',t('practice.restart'),'small secondary')}</div>` : ''}
      ${alerts}
    </div>
    <div class="clarification-dock practice-controls">
      ${saveStatus}
      ${practice.hint && !closed ? `<div class="hint-box" role="note"><span>${t('practice.hint')}</span><p>${escape(practice.hint)}</p>${button('hint-use',t('practice.useHint'),'small text')}</div>` : ''}
      ${closed ? '' : `<div class="practice-tools">${button('hint',t('practice.getHint'),'small text', awaitingReply ? 'disabled' : '')}</div>`}
      <div class="composer"><textarea id="message" rows="1" aria-label="${escape(t('practice.messageTo', {role:practice.roleLabel}))}" placeholder="${escape(t('practice.placeholder', {role:practice.roleLabel}))}" ${awaitingReply || closed ? 'disabled' : ''}>${escape(draft.message || '')}</textarea>
        ${button('message',t('common.send'),'primary', !draft.message?.trim() || awaitingReply || closed ? 'disabled' : '')}</div>
    </div>`;
}

function content(){
  const s=active,d=drafts[screen]||{};
  const candidatePending=s?.summaryCandidate&&!s.summaryCandidate.confirmedRevision;
  if(screen==='home')return homeContent();
  if (screen === 'login' || screen === 'signup') return authContent(screen === 'signup');
  if (screen === 'concern') return `<div class="intro"><h2>${t('concern.title')}</h2></div>
    ${guide()}
    <label class="field" for="concern">${t('concern.label')}<textarea id="concern" rows="5" placeholder="${escape(t('concern.placeholder'))}">${escape(concern)}</textarea></label>
    ${config.consentRequired ? `<p class="hint">${t('concern.relationHint')}</p>${consentBox(config.relay)}` : ''}
    <div class="actions">${button('create',t('concern.start'),'primary',!concern.trim() || (config.consentRequired && !consentGiven()) ? 'disabled' : '')}</div>`;
  if (screen === 'summary') {
    const values = summaryValues();
    return `<div class="intro"><h2>${t('summary.title')}</h2><p class="hint">${t('summary.hint')}</p></div>
      ${candidatePending && s.summary ? button('candidate',t('summary.candidate'),'secondary') : ''}
      ${Object.entries(summaryLabels()).map(([key,label])=>`<label class="field summary-field" for="summary-${key}">
        <span class="field-label">${label}<small>${s.summary ? t('summary.confirmed') : t('summary.suggested')}</small></span>
        <textarea id="summary-${key}" data-summary="${key}" rows="2">${escape(values[key] || '')}</textarea>
      </label>`).join('')}
      <div class="actions">
        ${button('practice-start',t('summary.practice'),'primary')}
        <div class="action-row">${button('summary-save',t('common.saveChanges'),'secondary')}${go('clarification',t('summary.more'),'secondary')}</div>
      </div>`;
  }
  if (screen === 'transcript') {
    const completed = s.status === 'completed';
    return `<div class="transcript">${renderMessages(s.practice.messages)}</div>
      <div class="actions">${go(completed ? 'feedback' : 'reflection', completed ? t('transcript.toFeedback') : t('transcript.toReflection'), 'secondary')}</div>`;
  }
  if (screen === 'reflection') {
    const turns = s.practice.messages.filter(message => message.role === 'user');
    return `<div class="reflection-note">
      <div class="reflection-recap">
        <div class="reflection-meta">
          <span>${turns.length ? t('reflection.last', {count:turns.length}) : t('reflection.none')}</span>
          ${go('transcript',t('feedback.transcript'),'small text')}
        </div>
        ${turns.length ? `<blockquote>${escape(turns.at(-1).content)}</blockquote>` : ''}
      </div>
      <h2><label for="thought">${t('reflection.question')}</label></h2>
      <textarea id="thought" rows="4" placeholder="${escape(t('reflection.placeholder'))}">${escape(d.thought ?? s.reflection.thought)}</textarea>
    </div>
    <div class="actions">${turns.length ? button('feedback',t('reflection.feedback'),'primary')
      : button('practice-finish',t('card.report'),'primary')}</div>`;
  }
  if (screen === 'me') return `<div class="card profile-card">
    <span class="profile-avatar" aria-hidden="true">${t('label.me')}</span>
    <div><h2>${escape(account.name)}</h2><p class="hint">${escape(account.email)}</p></div>
  </div>
  <div class="home-group"><h2>${t('me.settings')}</h2>
    <div class="settings-list">${go('language',`${globeIcon}<span>${t('screen.language')}</span><small>${i18n.name(i18n.lang())}</small>`,'language-row')}</div>
    <div class="settings-list">${go('profile',t('screen.profile'))}${go('password',t('screen.password'))}${go('logout',t('screen.logout'))}</div>
    ${go('withdrawal',t('screen.withdrawal'),'text danger')}
  </div>`;
  if(screen==='profile')return `<div class="intro"><h2>${t('profile.title')}</h2><p class="hint">${t('profile.hint')}</p></div><form id="profile-form">${input('name',t('field.name'),'text',account.name,'','name')}${input('email',t('field.email'),'email',account.email,'','email')}</form><div class="actions">${button('profile-save',t('common.saveChanges'),'primary')}</div>`;
  if(screen==='password')return `<div class="intro"><h2>${t('password.title')}</h2></div><form id="password-form">${input('currentPassword',t('field.currentPassword'),'password','','','current-password')}${input('newPassword',t('field.newPassword'),'password','',t('field.minLength',{n:config.passwordMinLength||8}),'new-password')}${input('passwordConfirmation',t('field.newPasswordConfirm'),'password','','','new-password')}</form><div class="actions">${button('password-save',t('password.submit'),'primary')}</div>`;
  if(screen==='logout')return `<div class="intro"><h2>${t('logout.title')}</h2><p class="hint">${t('logout.hint')}</p></div><div class="actions">${go('me',t('common.cancel'))}${button('logout',t('screen.logout'),'primary')}</div>`;
  if(screen==='withdrawal')return `<div class="intro"><h2>${t('withdrawal.title')}</h2><p class="hint">${t('withdrawal.hint')}</p></div><p class="hint">${t('withdrawal.external')}</p><div class="actions">${go('me',t('common.cancel'))}${button('withdraw',t('withdrawal.submit'),'danger')}</div>`;
  if(screen==='language')return languageContent();
  if(screen==='report')return reportEditor.content();
  if(screen==='counseling')return counselingContent();
  if(screen==='center')return centerContent();
  if(screen==='apply')return applyContent();
  if(screen==='applied')return appliedContent();
  if(screen==='admin-login')return adminLoginContent();
  if(screen==='admin-list')return adminListContent();
  if(screen==='admin-detail')return adminDetailContent();
  return '';
}
// 두 언어를 각 언어 이름으로 보여 준다. 누르면 바로 바뀐다(로그인 화면의 지구본 메뉴, 마이페이지 언어 설정).
function languageOptions(cls, id = '') {
  return `<div class="${cls}"${id ? ` id="${id}"` : ''} role="group" aria-label="${escape(t('screen.language'))}">${i18n.LANGUAGES.map(({code, name}) =>
    `<button type="button" data-action="set-language" data-language="${code}" lang="${code}" aria-pressed="${i18n.lang() === code}">${name}</button>`).join('')}</div>`;
}
// 마이페이지 언어 설정: 누르면 계정에 저장하고 바로 바꾼다. 저장에 실패하면 지금 언어를 유지한 채 고른 값을 남긴다.
function languageContent() {
  const chosen = languagePending || i18n.lang();
  return `<div class="intro"><h2>${t('language.title')}</h2><p class="hint">${t('language.subtitle')}</p></div>
    <div class="card language-card" role="group" aria-label="${escape(t('screen.language'))}">${i18n.LANGUAGES.map(({code, name}) =>
      `<button type="button" class="language-choice" data-action="set-language" data-language="${code}" lang="${code}" aria-pressed="${chosen === code}"><span class="radio-dot" aria-hidden="true"></span>${name}</button>`).join('')}</div>
    ${languagePending ? `<div class="panel language-failed" role="alert"><p>${t('language.failed')}</p>${button('language-retry', t('language.retry'), 'small secondary')}</div>` : ''}
    ${languageNotice ? `<section class="card language-updated" role="status"><h3>${t('language.updated')}</h3><p>${t('language.updatedCopy')}</p>${button('language-ok', t('common.ok'), 'secondary')}</section>` : ''}
    <p class="hint">${t('language.note')}</p>`;
}

// ---- 상담 신청: 센터 목록 → 센터 상세 → 리포트 선택·한국어 미리보기 → 확인 창 → 제출 완료
const languageTags = codes => `<div class="tags">${codes.map(code => `<span class="tag">${t('language.' + code)}</span>`).join('')}</div>`;
function reportPreview(report) {
  return `<section class="card report-sheet" lang="ko"><h3>${escape(report.title)}</h3>${report.sections.map(item =>
    `<h4>${escape(item.heading)}</h4><p>${escape(item.text)}</p>`).join('')}</section>`;
}
function counselingContent() {
  const selected = counseling.eligible.find(item => item.sessionId === counseling.preselect);
  return `<div class="intro"><h2>${t('counsel.findTitle')}</h2><p class="hint">${t('counsel.findCopy')}</p></div>
    ${selected ? `<p class="panel selected-chat">${escape(t('counsel.selectedChat', {title: selected.title}))}</p>` : ''}
    ${counseling.centers.length ? counseling.centers.map(center => `<article class="card center-card">
      <div class="card-heading"><h3>${escape(center.name)}</h3>${center.sample ? `<span class="tag">${t('counsel.sample')}</span>` : ''}</div>
      <p class="hint">${escape(center.region)} · ${escape(center.modes)}</p>
      ${languageTags(center.languages)}
      ${button('center-open', t('counsel.viewCenter'), 'secondary', `data-center="${escape(center.id)}"`)}
    </article>`).join('') : `<div class="empty">${t('counsel.noCenters')}</div>`}
    <p class="hint footnote">${t('counsel.sampleNote')}</p>`;
}
function centerContent() {
  const center = counseling.center;
  if (!center) return '';
  return `<section class="card center-summary">
      ${center.sample ? `<span class="tag">${t('counsel.sampleCenter')}</span>` : ''}
      <h2>${escape(center.name)}</h2><p>${escape(center.region)} · ${escape(center.modes)}</p>${languageTags(center.languages)}
    </section>
    <section class="card center-info"><h3>${t('counsel.intro')}</h3><p>${escape(center.intro)}</p></section>
    <section class="card center-info"><h3>${t('counsel.guide')}</h3><p>${escape(center.guide)}</p></section>
    ${center.accepting ? '' : `<p class="hint" role="note">${t('counsel.closed')}</p>`}
    <div class="actions">${button('center-apply', t('counsel.apply'), 'primary', center.accepting ? '' : 'disabled')}</div>`;
}
function applyContent() {
  const center = counseling.center, items = counseling.eligible;
  if (!center) return '';
  if (!items.length) return `<div class="intro"><h2>${t('apply.title')}</h2></div><div class="empty">${t('apply.empty')}</div>
    <div class="actions">${go('home', t('applied.home'), 'secondary')}</div>`;
  const chosen = items.find(item => item.sessionId === counseling.selected);
  return `<div class="intro"><h2>${t('apply.title')}</h2><p class="hint">${t('apply.copy')}</p></div>
    <section class="card apply-center"><span class="hint">${t('apply.selectedCenter')}</span><strong>${escape(center.name)}</strong>${center.sample ? `<span class="hint">${t('counsel.sampleCenter')}</span>` : ''}</section>
    <h3 class="section-label" id="apply-chats">${t('apply.chooseChat')}</h3>
    <div class="apply-options" role="group" aria-labelledby="apply-chats">${items.map(item =>
      `<button type="button" class="apply-option" data-action="apply-pick" data-session="${escape(item.sessionId)}" aria-pressed="${item.sessionId === counseling.selected}"><span class="radio-dot" aria-hidden="true"></span><span><strong>${escape(item.title)}</strong><small>${escape(t('apply.completedOn', {date: formatDate(item.completedAt)}))}</small></span></button>`).join('')}</div>
    <p class="hint">${t('apply.pickHint')}</p>
    <div class="difficulty"><span id="preferred-label">${t('apply.preferred')}</span><div class="chips two" role="group" aria-labelledby="preferred-label">${['ko', 'en'].map(code =>
      `<button type="button" class="chip" data-action="apply-language" data-language="${code}" aria-pressed="${counseling.preferred === code}">${t('language.' + code)}</button>`).join('')}</div></div>
    <h3 class="section-label">${t('apply.previewTitle')}</h3>
    ${chosen ? reportPreview(chosen.report) : `<div class="empty">${t('apply.noPreview')}</div>`}
    <div class="actions">${button('apply-submit', t('apply.submit'), 'primary', chosen ? '' : 'disabled')}</div>
    <p class="hint">${t('apply.koreanNote')}</p>`;
}
function appliedContent() {
  const done = counseling.applied;
  return `<section class="card applied-card" role="status"><span class="tag tag-blue">${t('applied.tag')}</span>
    <h2>${t('applied.title')}</h2><p>${t('applied.copy')}</p>
    ${done ? `<p class="hint">${escape(done.centerName)} · ${escape(formatDate(done.submittedAt))}</p>` : ''}
    ${go('home', t('applied.home'), 'secondary')}</section>`;
}

// ---- 상담사(상담센터 관리자): 로그인 → 소속 센터의 신청 목록(상태 필터) → 신청 상세(제출 당시 한국어 리포트)
const statusTag = status => `<span class="tag${status === 'NEW' ? ' tag-blue' : ''}">${t('admin.status.' + status)}</span>`;
function adminLoginContent() {
  return `<div class="intro"><h2>${t('admin.loginTitle')}</h2><p class="hint">${t('admin.loginCopy')}</p></div>
    <form id="admin-form">${input('email', t('field.email'), 'email', '', t('field.emailPlaceholder'), 'username')}${input('password', t('field.password'), 'password', '', t('field.passwordPlaceholder'), 'current-password')}</form>
    <div class="actions"><button type="submit" form="admin-form" class="primary">${t('auth.login')}</button>${go('login', t('admin.toUser'), 'secondary')}</div>`;
}
function adminListContent() {
  return `<div class="intro"><h2>${t('admin.listTitle')}</h2><p class="hint">${t('admin.listCopy')}</p>
      ${admin ? `<p class="hint">${escape(admin.centerName)} · ${escape(admin.name)}</p>` : ''}</div>
    <div class="tags filter-tags" role="group" aria-label="${escape(t('admin.filter'))}">${['ALL', 'NEW', 'REVIEWED'].map(value =>
      `<button type="button" class="tag-button" data-action="admin-filter" data-filter="${value}" aria-pressed="${adminFilter === value}">${t('admin.filter.' + value)}</button>`).join('')}</div>
    ${adminApplications.length ? adminApplications.map(item => `<article class="card application-card">
      <div class="card-heading"><h3>${escape(item.applicantName)}</h3>${statusTag(item.status)}</div>
      <p>${escape(t('admin.preferred', {language: t('language.' + item.preferredLanguage)}))}</p>
      <p>${escape(t('admin.submitted', {date: formatDate(item.submittedAt)}))}</p>
      ${button('admin-open', t('admin.view'), 'secondary', `data-application="${escape(item.id)}"`)}
    </article>`).join('') : `<div class="empty">${t('admin.empty')}</div>`}`;
}
function adminDetailContent() {
  const item = adminDetail;
  if (!item) return '';
  return `<section class="card application-card">
      <div class="card-heading"><h2>${escape(item.applicantName)}</h2>${statusTag(item.status)}</div>
      <p>${escape(t('admin.preferred', {language: t('language.' + item.preferredLanguage)}))}</p>
      <p>${escape(t('admin.submitted', {date: formatDate(item.submittedAt)}))}</p>
      ${item.reviewedAt ? `<p class="hint">${escape(t('admin.reviewed', {date: formatDate(item.reviewedAt), name: item.reviewedBy || ''}))}</p>` : ''}
    </section>
    <h3 class="section-label">${t('admin.reportTitle')}</h3>
    ${reportPreview(item.report)}
    <p class="hint">${escape(t('admin.version', {version: item.reportVersion}))}</p>
    <div class="actions">${item.status === 'REVIEWED' ? '' : button('admin-review', t('admin.review'), 'primary')}${go('admin-list', t('admin.back'), 'secondary')}</div>`;
}
function languagePicker() {
  const label = `${t('language.button')} · ${i18n.name(i18n.lang())}`;
  return `<div class="language-picker">${button('language-menu', `${globeIcon}<span>${i18n.name(i18n.lang())}</span>`, 'language-button',
    `aria-label="${escape(label)}" aria-expanded="${languageOpen}"${languageOpen ? ' aria-controls="language-menu"' : ''}`)}${languageOpen ? languageOptions('language-menu', 'language-menu') : ''}</div>`;
}
function fitClarificationViewport(log = app.querySelector('.clarification-log')) {
  const viewport = window.visualViewport;
  if (!log || !viewport || viewport.scale !== 1) {
    app.style.removeProperty('--clarification-visible-height');
    return;
  }
  const atBottom = log.scrollHeight - log.clientHeight - log.scrollTop < 24;
  app.style.setProperty('--clarification-visible-height', `${viewport.height}px`);
  if (atBottom) log.scrollTop = log.scrollHeight;
}

function render(){
  const oldLog = app.querySelector('.clarification-log');
  const oldScroll = oldLog?.scrollTop;
  const previousTurn = oldLog?.dataset.lastMessage;
  // 위기 신호가 있으면 대화 단계 대신 도움 안내와 지원 대화를 먼저 보여 준다(AI 설계 3장).
  const crisis = active && (steps.includes(screen) || screen === 'transcript') ? active.ai?.safety?.crisis : null;
  const isClarification = screen === 'clarification' && !crisis;
  const isFeedback = screen === 'feedback' && !crisis;
  const isPractice = screen === 'practice' && !crisis;
  app.classList.toggle('clarification-shell', isClarification || isPractice);
  app.classList.toggle('feedback-shell', isFeedback);
  app.classList.toggle('practice-shell', isPractice);
  app.classList.toggle('reflection-shell', screen === 'reflection' && !crisis);
  const hasTabs = account && ['home','counseling','me'].includes(screen);
  app.classList.toggle('has-main-tabs', Boolean(hasTabs));
  const tabScreens = ['home','counseling','me'];
  const showBack = !['home','login','admin-list'].includes(screen) && (!tabScreens.includes(screen) || !tabScreens.includes(trail.at(-1)));
  const showMenu = account && ['summary','practice','reflection','feedback','transcript','report'].includes(screen);
  const screenStyle = crisis ? 'crisis-screen' : ({
    home:'home-screen', login:'auth-screen', signup:'auth-screen',
    practice:'clarification-screen practice-screen', clarification:'clarification-screen', feedback:'feedback-screen', reflection:'reflection-screen',
  })[screen] || '';
  const saveStatus = '<div id="save-status" class="save-status" role="status" aria-live="polite"></div>';
  const modeBadge = steps.includes(screen) ? `<span class="mode">${mode()}</span>` : '';
  const pending = active?.pendingOperation && steps.includes(screen)
    ? `<div class="panel"><p>${t('pending.note')}</p>${button('reload-session',t('pending.reload'),'small')}${button('operation-reset',t('pending.reset'),'small')}</div>`
    : '';
  const error = `${errorCrisis ? crisisCard(errorCrisis) : ''}<p id="error" class="error" role="alert">${escape(errorMessage)}</p>${active && errorMessage ? button('reload-session',t('error.reload'),'small') : ''}`;
  const consentPanel = active && steps.includes(screen) ? sessionConsent(active) : '';
  const readOnly = active?.status === 'completed' && ['feedback','transcript'].includes(screen)
    ? `<p class="readonly">${t('readonly')}</p>` : '';
  // 처음 화면(로그인·회원가입)에는 지구본 언어 버튼을 둔다. 로그인한 뒤에는 마이페이지에서 바꾼다.
  const showLanguage = !account && ['login','signup'].includes(screen);
  app.innerHTML = `<header class="header">
      ${showBack ? button('back','‹','back',`aria-label="${t('header.back')}"`) : ''}
      <h1>${t('screen.' + screen)}</h1>
      ${showLanguage ? languagePicker() : ''}
      ${admin && ['admin-list','admin-detail'].includes(screen) ? button('admin-logout', t('admin.logout'), 'small text') : ''}
      ${isPractice ? button('practice-finish',t('practice.finish'),'small text') : ''}
      ${showMenu ? button('menu','···','menu-button',`aria-label="${t('header.more')}" aria-expanded="${menuOpen}"`) : ''}
      ${menuOpen ? `<nav class="menu" id="menu" aria-label="${t('header.menu')}">${go('home',t('common.home'))}${go('me',t('menu.me'))}</nav>` : ''}
    </header>
    <section class="screen ${screenStyle}" aria-busy="${busy}"${hasTabs ? ` aria-label="${t('header.main')}" tabindex="0"` : ''}>
      ${isClarification ? clarificationContent(active, consentPanel + pending + error, saveStatus, modeBadge)
        : isPractice ? practiceContent(active, drafts.practice || {}, consentPanel + pending + error, saveStatus, modeBadge)
        : isFeedback ? feedbackContent(active, consentPanel + pending + readOnly + error, saveStatus, modeBadge)
        : crisis ? crisisContent(active) + error
        : consentPanel + pending + readOnly + content() + error + modeBadge}
    </section>
    ${isClarification || isPractice || isFeedback ? '' : saveStatus}
    ${hasTabs ? mainTabs() : ''}`;
  app.querySelectorAll('form').forEach(form=>form.addEventListener('submit',event=>{event.preventDefault();run(()=>act(screen==='signup'||screen==='login'?'auth':screen==='admin-login'?'admin-login':screen==='profile'?'profile-save':'password-save'));}));
  if (isFeedback) feedbackCard.mount(app.querySelector('.feedback-screen'), active.feedback);
  if(busy)app.querySelectorAll('button,input,textarea').forEach(node=>node.disabled=true);updateSaveStatus();
  const log = app.querySelector('.clarification-log');
  fitClarificationViewport(log);
  if (log) {
    const follow = !oldLog || oldLog.dataset.session !== log.dataset.session
      || oldLog.dataset.lastMessage !== log.dataset.lastMessage || errorMessage;
    log.scrollTop = follow ? log.scrollHeight : oldScroll;
    if (isPractice && previousTurn !== log.dataset.lastMessage) {
      const row = log.querySelector('.message-row.assistant:last-child');
      const sprite = row?.querySelector('.coach-sprite');
      if (sprite) speakingCharacter.play(sprite, row.querySelector('.bubble'));
    }
  }
  if (focusAfterRender) { app.querySelector(focusAfterRender)?.focus(); focusAfterRender = null; }
}
function formData(id){const form=document.getElementById(id);return form.reportValidity()?Object.fromEntries(new FormData(form)):null;}
async function sessionScreen(session, preferReport = false) {
  if (session.status !== 'completed') return session.currentStep;
  if (!preferReport && session.currentStep !== 'report') return 'feedback';
  const saved = session.counseling?.report ? await api(`/sessions/${encodeURIComponent(session.sessionId)}/counseling-report`) : null;
  reportEditor.open(session, saved);
  return 'report';
}
async function openSession(id, preferReport = false) {
  await saveDraft(true);
  const selected = await api(`/sessions/${encodeURIComponent(id)}`);
  const next = await sessionScreen(selected, preferReport);
  setActive(selected, true);
  trail.push(screen);
  screen = next;
  errorMessage = selected.lastError?.message || '';
  route();
}
async function openFinishedReport(session) {
  const next = await sessionScreen(session, true);
  trail = ['home'];
  await navigate(next, false);
}
async function act(action,target){
  if(action==='operation-reset'){await command('operations/reset');return;}
  if(action==='reload-session'){
    const dirty=steps.includes(screen)&&JSON.stringify(active.drafts[screen]||{})!==JSON.stringify(drafts[screen]||{});
    if(dirty&&!window.confirm(t('confirm.reload')))return;
    const restored = await api(`/sessions/${active.sessionId}`);
    const finishedFeedback = screen === 'feedback' && active.status !== 'completed' && restored.status === 'completed';
    setActive(restored, true);
    if (finishedFeedback || (restored.currentStep === 'report' && steps.includes(screen))) await openFinishedReport(restored);
    return;
  }
  if(action==='menu'){menuOpen=!menuOpen;render();return;}
  if(action==='language-menu'){languageOpen=!languageOpen;focusAfterRender=languageOpen?'#language-menu [aria-pressed="true"]':'[data-action="language-menu"]';return;}
  if(action==='set-language'||action==='language-retry'){
    const code=action==='language-retry'?languagePending:target.dataset.language,fromMenu=languageOpen;languageOpen=false;
    focusAfterRender=fromMenu?'[data-action="language-menu"]':'.language-card [aria-pressed="true"]';
    if(!code||(code===i18n.lang()&&!languagePending))return;
    if(account&&code!==account.appLanguage){
      // 로그인했으면 계정에 먼저 저장한다. 실패하면 지금 언어를 그대로 쓰고, 고른 값을 남겨 다시 시도하게 한다
      languagePending=code;languageNotice=false;
      const saved=await api('/me/preferences/language',{appLanguage:code},'PATCH');
      account={...account,appLanguage:saved.appLanguage};
    }
    languagePending=null;
    if(code===i18n.lang())return;
    i18n.set(code);saveNote='';languageNotice=screen==='language';
    // 서버가 만드는 표시값(연습 배지·난이도·안내 문구)도 새 언어로 다시 받는다. 쓰던 입력은 그대로 둔다.
    if(active){const id=active.sessionId;await serialize(async()=>{if(active?.sessionId===id)setActive(await api(`/sessions/${encodeURIComponent(id)}`));});}
    return;
  }
  if(action==='language-ok'){languageNotice=false;return;}
  if(action==='back'){if(menuOpen){menuOpen=false;render();return;}if(!trail.length&&!account&&!adminScreens.includes(screen)){history.back();return;}const destination=screen==='concern'?'home':trail.pop()||(account?'home':'login');if(screen==='concern'){concern='';creationKey=null;}await navigate(destination,false);return;}
  if(action==='auth'){const data=formData('auth-form');if(!data)return;if(screen==='signup'&&data.password!==data.passwordConfirmation)throw new Error(t('error.passwordMismatch'));account=await api(`/auth/${screen==='signup'?'sign-up':'login'}`,data);useAccountLanguage();forms={};active=null;drafts={};counseling=freshCounseling();await navigate('home');return;}
  if(action==='new'){concern='';creationKey=null;await navigate('concern');active=null;drafts={};return;}
  if(action==='open'||action==='report'){await openSession(target.dataset.session, action==='report');return;}
  if(action==='report-apply'){counseling={...freshCounseling(),preselect:active.sessionId};await navigate('counseling');return;}
  if(action.startsWith('report-')) { await reportEditor.act(action,active); return; }
  // 상담 신청: 하단 탭에서는 대화를 직접 고르고, 대화 카드·리포트에서 들어오면 그 대화를 미리 고른다
  if(action==='open-counseling'){counseling=freshCounseling();if(screen==='counseling')await loadCounseling();else await navigate('counseling');return;}
  if(action==='apply-card'){counseling={...freshCounseling(),preselect:target.dataset.session};await navigate('counseling');return;}
  if(action==='center-open'){counseling.center=await api('/counseling-centers/'+encodeURIComponent(target.dataset.center));await navigate('center');return;}
  if(action==='center-apply'){
    counseling.eligible=await api('/me/counseling/eligible-conversations');
    counseling.selected=counseling.eligible.some(item=>item.sessionId===counseling.preselect)?counseling.preselect:null;
    counseling.preferred=i18n.lang();counseling.applyKey=null;await navigate('apply');return;
  }
  if(action==='apply-pick'){counseling.selected=target.dataset.session;counseling.applyKey=null;return;}
  if(action==='apply-language'){counseling.preferred=target.dataset.language;counseling.applyKey=null;return;}
  if(action==='apply-submit'){openApplyDialog();return;}
  // 상담사 화면
  if(action==='admin-login'){const data=formData('admin-form');if(!data)return;admin=await api('/admin/auth/login',data);forms={};adminFilter='ALL';trail=[];await navigate('admin-list',false);return;}
  if(action==='admin-filter'){adminFilter=target.dataset.filter;await loadAdminList();return;}
  if(action==='admin-open'){adminDetail=await api('/admin/counseling/applications/'+encodeURIComponent(target.dataset.application));await navigate('admin-detail');return;}
  if(action==='admin-review'){adminDetail={...adminDetail,...await api(`/admin/counseling/applications/${encodeURIComponent(adminDetail.id)}/status`,{status:'REVIEWED'},'PATCH')};return;}
  if(action==='admin-logout'){await api('/admin/auth/logout',{});admin=null;adminApplications=[];adminDetail=null;adminFilter='ALL';trail=[];screen='admin-login';route();return;}
  if(action==='create'){if(!concern.trim())return;if(config.consentRequired&&!consentGiven())throw new Error(t('error.consent'));creationKey||=key();setActive(await api('/sessions',{initialConcern:concern,...(config.consentRequired?consentPayload():{})},'POST',creationKey),true);creationKey=null;consentDraft=freshConsent();drafts={};trail.push('home');screen='clarification';route();await command('clarification/questions');return;}
  if(action==='consent-give'){await command('consent',consentPayload());consentDraft=freshConsent();return;}
  if(action==='support'){const value=supportDraft;if(!value.trim())return;await command('support/messages',{content:value});supportDraft='';return;}
  if(action==='support-resume'){await command('support/resume');return;}
  if(action==='save-draft'){await saveDraft(true);return;}
  if(action==='question'){await saveDraft(true);await command('clarification/questions');return;}
  if(action==='answer'){const value=drafts.clarification?.answer;if(!value?.trim())return;await saveDraft(true);await command('clarification/answers',{content:value,questionId:active.clarification.messages.at(-1).id});drafts.clarification={answer:''};await command('clarification/questions');return;}
  if(action==='summarize'){await saveDraft(true);await command('summary/generations');if(active.currentStep!=='summary')return;drafts.summary=structuredClone(active.drafts.summary||{});trail.push(screen);screen='summary';route();return;}
  if(action==='candidate'){const candidate=active.summaryCandidate,preview=Object.entries(summaryLabels()).map(([k,label])=>`${label}\n${candidate[k]}`).join('\n\n');if(window.confirm(preview+'\n\n'+t('confirm.candidate'))){drafts.summary=Object.fromEntries(summaryKeys.map(k=>[k,candidate[k]]));await saveDraft(true);}return;}
  if(action==='summary-save'||action==='practice-start'){await saveDraft(true);const value=summaryValues();await command('summary',Object.fromEntries(summaryKeys.map(k=>[k,value[k]||''])),'PUT');drafts.summary=structuredClone(active.drafts.summary);saveNote=t('save.summarySaved');if(action==='practice-start'){restartPractice=false;practiceChoice=freshChoice();await command('practice/start');trail.push('summary');screen='practice';route();}return;}
  if(action==='goals'){await command('practice/start');return;}
  if(action==='pick-goal'){practiceChoice={...practiceChoice,goal:target.dataset.goal,partner:target.dataset.partner,custom:''};return;}
  if(action==='pick-difficulty'){practiceChoice.difficulty=target.dataset.difficulty;return;}
  if(action==='practice-setup'){const custom=practiceChoice.custom.trim(),goal=custom||practiceChoice.goal;if(!goal)throw new Error(t('error.pickGoal'));
    const partner=custom?(active.ai?.setup?.alternativeOnly?'trusted':'original'):practiceChoice.partner;
    await command('practice/setup',{goal,difficulty:practiceChoice.difficulty,partner});restartPractice=false;practiceChoice=freshChoice();return;}
  if(action==='practice-restart'){restartPractice=true;practiceChoice=freshChoice();return;}
  if(action==='hint'){await saveDraft(true);await command('practice/hints');return;}
  if(action==='hint-use'){const hint=active.ai?.practice?.hint;if(hint){drafts.practice={...(drafts.practice||{}),message:hint};saveNote=t('save.edited');}return;}
  if(action==='message'){const value=drafts.practice?.message;if(!value?.trim())return;await saveDraft(true);try{await command('practice/messages',{content:value});drafts.practice={message:''};}catch(error){if(error.saved)drafts.practice={message:''};throw error;}return;}
  if(action==='reply'){await command('practice/replies');return;}
  if(action==='practice-finish'){
    await saveDraft(true);
    const finished = await command('practice/finish');
    if (finished.currentStep === 'report') await openFinishedReport(finished);
    else { trail.push(screen); screen=finished.currentStep; route(); }
    return;
  }
  if(action==='feedback'){await saveDraft(true);await command('reflection',{thought:drafts.reflection?.thought??active.reflection.thought},'PUT');await command('feedback/generations');trail.push(screen);screen='feedback';route();return;}
  if(action==='complete'){await openFinishedReport(await command('complete'));return;}
  if(action==='profile-save'){const data=formData('profile-form');if(data){account=await api('/me',data,'PATCH');forms.profile={};await navigate('me');}return;}
  if(action==='password-save'){const data=formData('password-form');if(data){await api('/me/password',data);forms.password={};await navigate('me');}return;}
  if(action==='logout'){await api('/auth/logout',{});account=null;active=null;drafts={};forms={};sessions=[];trail=[];counseling=freshCounseling();screen='login';route();return;}
  if(action==='withdraw'){if(!window.confirm(t('confirm.withdraw')))return;await api('/me',{confirmation:'DELETE'},'DELETE');account=null;active=null;drafts={};forms={};sessions=[];trail=[];screen='login';route();}
}
async function run(fn, action){
  if (busy) return;
  app.querySelectorAll('form').forEach(form => { forms[screen] = Object.fromEntries(new FormData(form)); });
  const waitingForReply = screen === 'practice' && ['message', 'reply'].includes(action);
  const waitingForQuestion = screen === 'clarification' && ['answer', 'question'].includes(action);
  busy = true;
  errorMessage = '';
  errorCrisis = null;
  app.querySelectorAll('button').forEach(node => node.disabled = true);
  const section = app.querySelector('section');
  section?.setAttribute('aria-busy', 'true');
  if (waitingForReply) {
    section.querySelector('#message').readOnly = true;
    const log = section.querySelector('.practice-log');
    if (action === 'message') log.insertAdjacentHTML('beforeend', renderMessages([{role:'user', content:drafts.practice.message}]));
    const role = active?.ai?.practice?.roleLabel;
    log.insertAdjacentHTML('beforeend',`<p class="hint practice-typing" role="status">${role ? escape(t('practice.typingRole', {role})) : t('practice.typing')}</p>`);
    log.scrollTop = log.scrollHeight;
  } else if (waitingForQuestion) {
    const log = section.querySelector('.clarification-log');
    section.querySelector('#answer').readOnly = true;
    log.insertAdjacentHTML('beforeend',`<p class="hint clarification-wait" role="status">${t('clarify.waiting')}</p>`);
    log.scrollTop = log.scrollHeight;
  } else {
    section?.insertAdjacentHTML('beforeend',`<div class="busy-overlay" role="status" aria-live="polite"><div class="busy-card"><img src="/image.png" alt=""><strong>${t('busy.title')}</strong><span>${t('busy.copy')}</span><span class="loading-dots" aria-hidden="true"><i></i><i></i><i></i></span></div></div>`);
  }
  try {
    await fn();
  } catch (error) {
    errorMessage = error.message;
    errorCrisis = error.crisis || null;
  } finally {
    busy = false;
    render();
  }
}
window.visualViewport?.addEventListener('resize', () => fitClarificationViewport());

// 상담 신청 확인 창: '돌아가기'는 선택을 그대로 두고 닫는다. 실패하면 선택과 요청 키를 유지해 다시 보낸다.
const applyDialog = document.getElementById('apply-dialog');
const submitApply = applyDialog.querySelector('[data-submit]');
const backApply = applyDialog.querySelector('[data-back]');
function openApplyDialog() {
  const chosen = counseling.eligible.find(item => item.sessionId === counseling.selected);
  if (!chosen || !counseling.center || applyDialog.open) return;
  counseling.applyKey ||= key();  // 같은 선택을 다시 보내면 같은 키: 응답이 끊겨도 신청은 한 건
  applyDialog.querySelector('#apply-dialog-description').textContent = t('apply.confirmCopy', {center: counseling.center.name});
  applyDialog.querySelector('[role="alert"]').textContent = '';
  applyDialog.showModal();
}
backApply.addEventListener('click', () => applyDialog.close());
applyDialog.addEventListener('cancel', event => { if (submitApply.disabled) event.preventDefault(); });
submitApply.addEventListener('click', async () => {
  const chosen = counseling.eligible.find(item => item.sessionId === counseling.selected);
  if (submitApply.disabled || !applyDialog.open || !chosen) return;
  submitApply.disabled = backApply.disabled = true;
  submitApply.textContent = t('apply.submitting');
  applyDialog.querySelector('[role="alert"]').textContent = '';
  try {
    counseling.applied = await api('/me/counseling/applications', {sessionId: chosen.sessionId, centerId: counseling.center.id,
      reportVersion: chosen.report.version, preferredLanguage: counseling.preferred}, 'POST', counseling.applyKey);
    counseling.applyKey = null;
    applyDialog.close();
    trail.push(screen); screen = 'applied'; errorMessage = ''; route(); render();
  } catch (error) {
    if (!account || ['REPORT_CHANGED', 'ALREADY_APPLIED', 'REPORT_NOT_FOUND', 'CENTER_NOT_ACCEPTING'].includes(error.code)) {
      // 미리 본 리포트가 바뀌었거나 더 낼 수 없다: 최신 리포트를 다시 받아 확인하게 한다
      applyDialog.close();
      counseling.applyKey = null;
      if (account) {
        try { counseling.eligible = await api('/me/counseling/eligible-conversations'); } catch { /* 아래 오류 안내로 충분하다 */ }
        if (!counseling.eligible.some(item => item.sessionId === counseling.selected)) counseling.selected = null;
      }
      errorMessage = error.message; render();
    } else {
      applyDialog.querySelector('[role="alert"]').textContent = error.message;
    }
  } finally {
    submitApply.disabled = backApply.disabled = false;
    submitApply.textContent = t('apply.confirmSubmit');
  }
});

const deleteDialog = document.getElementById('delete-dialog');
const confirmDelete = deleteDialog.querySelector('[data-confirm]');
const cancelDelete = deleteDialog.querySelector('[data-cancel]');
function askToDelete(id) {
  const session = sessions.find(item => item.sessionId === id);
  if (busy || !session || deleteDialog.open) return;
  deleteDialog.dataset.session = id;
  deleteDialog.querySelector('#delete-session-title').textContent = session.title;
  deleteDialog.querySelector('[role="alert"]').textContent = '';
  deleteDialog.showModal();
}
cancelDelete.addEventListener('click', () => deleteDialog.close());
deleteDialog.addEventListener('cancel', event => {
  if (confirmDelete.disabled) event.preventDefault();
});
confirmDelete.addEventListener('click', async () => {
  if (confirmDelete.disabled || !deleteDialog.open) return;
  const id = deleteDialog.dataset.session;
  confirmDelete.disabled = cancelDelete.disabled = true;
  confirmDelete.textContent = t('delete.deleting');
  deleteDialog.querySelector('[role="alert"]').textContent = '';
  try {
    await api('/sessions/' + encodeURIComponent(id), {}, 'DELETE');
  } catch (error) {
    if (screen === 'login') {
      deleteDialog.close();
      errorMessage = error.message;
      route();
      render();
      return;
    }
    if (error.code !== 'SESSION_NOT_FOUND') {
      deleteDialog.querySelector('[role="alert"]').textContent = error.message;
      return;
    }
  } finally {
    confirmDelete.disabled = cancelDelete.disabled = false;
    confirmDelete.textContent = t('delete.confirm');
  }
  const scroll = app.querySelector('.home-screen')?.scrollTop || 0;
  sessions = sessions.filter(item => item.sessionId !== id);
  if (active?.sessionId === id) {
    active = null;
    drafts = {};
    trail = trail.filter(page => !steps.includes(page) && !['transcript','report'].includes(page));
  }
  deleteDialog.close();
  render();
  const home = app.querySelector('.home-screen');
  if (home) { home.scrollTop = scroll; home.focus({preventScroll:true}); }
});

let gesture = null;
app.addEventListener('pointerdown', event => {
  const card = event.target.closest('[data-card-id]');
  if (busy || !card || event.target.closest('button') || !event.isPrimary || event.button !== 0) return;
  gesture = {id:event.pointerId, card, x:event.clientX, y:event.clientY, offset:0};
});
app.addEventListener('pointermove', event => {
  if (gesture?.id !== event.pointerId) return;
  const dx = event.clientX - gesture.x, dy = Math.abs(event.clientY - gesture.y);
  if (dy > 12 && dy > dx) { clearGesture(); return; }
  if (dx < 8 && !gesture.offset) return;
  if (!gesture.card.hasPointerCapture(event.pointerId)) gesture.card.setPointerCapture(event.pointerId);
  gesture.offset = Math.max(0, Math.min(dx, 96));
  gesture.card.style.transform = `translateX(${gesture.offset}px)`;
});
function clearGesture() {
  if (gesture) gesture.card.style.removeProperty('transform');
  gesture = null;
}
app.addEventListener('pointercancel', clearGesture);
app.addEventListener('lostpointercapture', event => {
  if (gesture?.id === event.pointerId && event.target === gesture.card) clearGesture();
});
app.addEventListener('pointerup', event => {
  if (gesture?.id !== event.pointerId) return;
  const {card, offset} = gesture;
  clearGesture();
  if (offset >= 64) askToDelete(card.dataset.cardId);
});
app.addEventListener('click', event => {
  const target = event.target.closest('button');
  if (!target || target.disabled) return;
  if (target.dataset.action === 'delete-session') { askToDelete(target.dataset.session); return; }
  if (target.dataset.go && target.dataset.go !== screen) run(() => navigate(target.dataset.go));
  if (target.dataset.action) run(() => act(target.dataset.action, target), target.dataset.action);
});
app.addEventListener('input',event=>{
  const node=event.target;if(screen==='report'){reportEditor.input(node);return;}if(node.id==='concern'){concern=node.value;creationKey=null;const submit=app.querySelector('[data-action="create"]');if(submit)submit.disabled=!concern.trim()||(config.consentRequired&&!consentGiven());return;}
  if(node.id==='consent-transfer'||node.id==='consent-sensitive'){consentDraft[node.id==='consent-transfer'?'transfer':'sensitive']=node.checked;creationKey=null;
    const submit=app.querySelector('[data-action="create"]');if(submit)submit.disabled=!concern.trim()||!consentGiven();const give=app.querySelector('[data-action="consent-give"]');if(give)give.disabled=!consentGiven();return;}
  if(node.id==='redact-terms'){consentDraft.redact=node.value;creationKey=null;return;}
  if(node.id==='support'){supportDraft=node.value;const send=app.querySelector('[data-action="support"]');if(send)send.disabled=!node.value.trim();return;}
  if(node.id==='goal-custom'){practiceChoice.custom=node.value;app.querySelectorAll('.goal-option').forEach(option=>option.setAttribute('aria-pressed',String(!node.value.trim()&&practiceChoice.goal===option.dataset.goal&&practiceChoice.partner===option.dataset.partner)));
    const start=app.querySelector('[data-action="practice-setup"]');if(start)start.disabled=!practiceGoal();return;}
  if(!active||!steps.includes(screen))return;const field=node.dataset.summary||({answer:'answer',message:'message',thought:'thought'}[node.id]);if(!field)return;
  if(!drafts[screen])drafts[screen]=screen==='summary'?Object.fromEntries(summaryKeys.map(k=>[k,summaryValues()[k]||''])):{};drafts[screen][field]=node.value;
  const send=app.querySelector(`[data-action="${node.id==='answer'?'answer':'message'}"]`);if(send&&['answer','message'].includes(node.id))send.disabled=!node.value.trim();
  saveNote=t('save.edited');updateSaveStatus();clearTimeout(saveTimer);if(!autoSavePaused)saveTimer=setTimeout(()=>saveDraft().catch(error=>{errorMessage=error.message;const alert=document.getElementById('error');if(alert)alert.textContent=errorMessage;}),800);
});
app.addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing&&['answer','message','support'].includes(event.target.id)){event.preventDefault();run(()=>act(event.target.id),event.target.id);}});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&(menuOpen||languageOpen)){if(languageOpen)focusAfterRender='[data-action="language-menu"]';menuOpen=languageOpen=false;render();}});
document.addEventListener('click',event=>{if(menuOpen&&!event.target.closest('#menu')&&!event.target.closest('[data-action="menu"]')){menuOpen=false;render();}
  if(languageOpen&&!event.target.closest('.language-picker')){languageOpen=false;render();}});
window.addEventListener('beforeunload',event=>{if(active&&steps.includes(screen)&&JSON.stringify(active.drafts[screen]||{})!==JSON.stringify(drafts[screen]||{})){event.preventDefault();event.returnValue='';}});
window.addEventListener('pagehide',()=>{clearTimeout(saveTimer);if(!active||active.status==='completed'||!steps.includes(screen)||autoSavePaused)return;if(JSON.stringify(active.drafts[screen]||{})===JSON.stringify(drafts[screen]||{}))return;
  fetch(`/api/v1/sessions/${active.sessionId}/state`,{method:'PATCH',credentials:'same-origin',keepalive:true,headers:{'Content-Type':'application/json','X-Daon-Request':'1','X-Daon-Language':i18n.lang()},body:JSON.stringify({step:screen,draft:drafts[screen]||{},expectedVersion:active.version})}).catch(()=>{});
});
(async()=>{try{config=await api('/config');
  if(location.hash.startsWith('#admin')){  // 상담사 화면은 상담사 세션으로만 연다
    try{admin=await api('/admin/me');await loadAdminList();screen='admin-list';}
    catch(error){admin=null;screen='admin-login';if(!['ADMIN_AUTH_REQUIRED','COUNSELOR_INACTIVE'].includes(error.code))errorMessage=error.message;}
    route();render();return;
  }
  account=await api('/me');useAccountLanguage();sessions=await api('/sessions');
  const match=location.hash.match(/^#session\/([a-zA-Z0-9-]+)\//);
  if(match){
    const selected=await api(`/sessions/${match[1]}`);
    screen=await sessionScreen(selected, location.hash.endsWith('/report'));
    setActive(selected,true);
  }else screen='home';
}catch(error){screen='login';if(error.code!=='AUTH_REQUIRED')errorMessage=error.message;}route();render();})();
