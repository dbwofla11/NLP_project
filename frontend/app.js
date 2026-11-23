'use strict';
const app=document.getElementById('app');
const steps=['clarification','summary','practice','reflection','feedback'];
const journey = ['concern', ...steps];
const stageNames = ['고민 입력', '상황 정리', '상황 요약', '대화 연습', '생각 돌아보기', '대화 피드백'];
const names={home:'나의 대화',concern:'상황 정리',clarification:'상황 정리',summary:'상황 요약',practice:'대화 연습',reflection:'대화 돌아보기',feedback:'대화 피드백',transcript:'대화 전체 기록',login:'로그인',signup:'회원가입',me:'마이페이지',profile:'계정 정보 수정',password:'비밀번호 변경',logout:'로그아웃',withdrawal:'회원 탈퇴',report:'상담 전 리포트'};
const summaryLabels={event:'일어난 일',feelings:'내가 느낀 점',unknowns:'아직 모르는 점',wishes:'내가 바라는 것'};
const guideMessages={concern:'기억나는 장면부터 적어 주세요. 한두 문장으로 시작해도 괜찮아요.',clarification:'질문에 하나씩 답하면서 어떤 일이 있었는지 정리해 볼게요.'};
function guide(){const message=guideMessages[screen];return message?`<aside class="guide" aria-label="단계 안내"><div class="guide-avatar"><img src="/image.png" alt=""></div><div class="guide-bubble"><span class="guide-label">다온 코치</span><p>${message}</p></div></aside>`:'';}
let screen='login',account=null,active=null,sessions=[],config={},drafts={},forms={},concern='',errorMessage='',busy=false,menuOpen=false;
let trail=[],saveTimer,autoSavePaused=false,saveNote='',queue=Promise.resolve(),creationKey=null;
// AI 연결: 시작 전 동의, 위기 화면의 지원 대화, 연습 목표 고르기는 화면에만 두는 입력이다.
const freshConsent=()=>({transfer:false,sensitive:false,redact:''});
const freshChoice=()=>({goal:null,partner:'original',custom:'',difficulty:'normal'});
let consentDraft=freshConsent(),supportDraft='',practiceChoice=freshChoice(),restartPractice=false,errorCrisis=null;
const uncertainRequests=new Map();
const escape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const key=()=>crypto.randomUUID();
const button=(action,label,cls='',attrs='')=>`<button type="button" class="${cls}" data-action="${action}" ${attrs}>${label}</button>`;
const go=(target,label,cls='')=>`<button type="button" class="${cls}" data-go="${target}">${label}</button>`;
const input=(id,label,type='text',value='',placeholder='',autocomplete='off')=>`<label class="field" for="${id}">${label}<input id="${id}" name="${id}" type="${type}" value="${escape(forms[screen]?.[id]??value)}" placeholder="${escape(placeholder)}" autocomplete="${autocomplete}" required></label>`;
const mode=()=>config.aiMode==='ai'?'AI 연결 모드':'예시 모드 · 실제 AI 미연결';
function serialize(fn){const pending=queue.then(fn);queue=pending.catch(()=>{});return pending;}
async function api(path,data,method='POST',requestKey){
  const options={method:data===undefined?'GET':method,credentials:'same-origin',headers:{'X-Daon-Request':'1'}};
  if(data!==undefined){options.headers['Content-Type']='application/json';options.body=JSON.stringify(data);}
  if(requestKey)options.headers['Idempotency-Key']=requestKey;
  let response;
  try{response=await fetch('/api/v1'+path,options);}catch{const error=new Error('서버에 연결하지 못했어요. 입력을 유지했어요. 저장 여부는 기록을 다시 열어 확인해 주세요.');error.uncertain=true;throw error;}
  const result=await response.json();
  if(!response.ok){const error=new Error(result.error?.message||'요청을 처리하지 못했어요.');error.code=result.error?.code;error.crisis=result.error?.crisis||null;
    if(result.data?.sessionId){active=result.data;error.saved=true;}
    if(response.status===401&&account){account=null;active=null;drafts={};screen='login';trail=[];}
    throw error;
  }
  return result.data;
}
function route(){history.replaceState(null,'',active && (steps.includes(screen)||['transcript','report'].includes(screen))?`#session/${active.sessionId}/${screen}`:`#${screen}`);}
function setActive(value,restoreDrafts=false){if(value?.sessionId!==active?.sessionId){restartPractice=false;practiceChoice=freshChoice();supportDraft='';}active=value;if(restoreDrafts){drafts=structuredClone(value.drafts||{});autoSavePaused=false;}updateSaveStatus();}
function updateSaveStatus(){const node=document.getElementById('save-status');if(node&&steps.includes(screen))node.innerHTML=escape(saveNote||(active?`마지막 저장 확인 · ${new Date(active.updatedAt).toLocaleTimeString('ko-KR')}`:''))+(autoSavePaused?button('save-draft','저장 다시 시도','small'):'');}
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
    saveNote='저장 중…';updateSaveStatus();
    try{await mutation('state',{step,draft},'PATCH');saveNote='';autoSavePaused=false;updateSaveStatus();}
    catch(error){autoSavePaused=true;saveNote='저장 실패 · 입력은 화면에 유지했어요.';updateSaveStatus();throw error;}
  });
}
async function navigate(target,remember=true){
  if(target===screen)return;await saveDraft(true);const previous=screen;
  if(active&&active.status!=='completed'&&steps.includes(target)){
    if(target==='practice'&&active.practice.finished)await command('practice/start');
    if(active.currentStep!==target)await command('state',{step:target,draft:drafts[target]||{}},'PATCH');
  }
  if(target==='home')sessions=await api('/sessions');if(remember)trail.push(previous);
  screen=target;menuOpen=false;errorMessage='';errorCrisis=null;route();render();window.scrollTo(0,0);
}
function renderMessages(messages){
  if(!messages.length)return '<div class="empty">아직 대화 기록이 없어요.</div>';
  const role = ['practice','transcript'].includes(screen) ? active?.ai?.practice?.roleLabel : '';
  const assistantLabel = message => message.kind === 'safety_check' ? '다온 · 확인'
    : screen === 'clarification' ? '정리 코치' : role ? `${role} (다온)` : '다온이';
  return `<div class="messages">${messages.map((message, index) => {
    const assistant = message.role === 'assistant';
    return `<div class="message-row ${message.role}">
      ${assistant ? `<div class="message-avatar">${screen === 'practice' && index === messages.length - 1 ? speakingCharacter.sprite() : '<img src="/image.png" alt="">'}</div>` : ''}
      <div class="message-body">
        <span class="message-label">${assistant ? escape(assistantLabel(message)) : '나'}</span>
        ${message.action ? `<span class="message-action">${escape(message.action)}</span>` : ''}
        <div class="bubble">${escape(message.content)}</div>
        ${message.mode === 'demo' ? '<span class="hint">예시 응답</span>' : ''}
      </div>
    </div>`;
  }).join('')}</div>`;
}
function summaryValues(){return drafts.summary||active.summary||active.summaryCandidate||{};}
const consentGiven=()=>consentDraft.transfer&&consentDraft.sensitive;
const splitTerms=value=>value.split(/[,，]/).map(term=>term.trim()).filter(term=>term.length>=2).slice(0,10);
const consentPayload=()=>({consent:{transfer:consentDraft.transfer,sensitive:consentDraft.sensitive},redactTerms:splitTerms(consentDraft.redact)});
function consentBox(relay){
  const transfer=relay?`답을 만들기 위해 대화 내용이 중계 서비스(${escape(relay)})를 거쳐 해외 AI API(OpenAI, 미국)로 전송되는 것을 확인했어요.`
    :'답을 만들기 위해 대화 내용이 해외 AI API(OpenAI, 미국)로 전송되는 것을 확인했어요.';
  return `<fieldset class="consent-box"><legend>시작 전에 확인해 주세요</legend>
    <label class="check-row"><input type="checkbox" id="consent-transfer" ${consentDraft.transfer?'checked':''}><span>${transfer} <b>필수</b></span></label>
    <label class="check-row"><input type="checkbox" id="consent-sensitive" ${consentDraft.sensitive?'checked':''}><span>마음 건강과 관련된 민감한 내용이 포함될 수 있음을 알고, 그 처리에 따로 동의해요. <b>필수</b></span></label>
    <label class="field" for="redact-terms"><span>가릴 이름 <small class="hint">선택</small></span><input id="redact-terms" type="text" maxlength="200" value="${escape(consentDraft.redact)}" placeholder="예: 김민수, 다온전자"></label>
    <p class="hint">실명이나 회사명을 적었다면 쉼표로 구분해 적어 주세요. AI에 보내기 전에 가려요. 다온은 AI이며 상담을 대신하지 않아요. 대화 기록은 내 계정에 저장돼요.</p>
  </fieldset>`;
}
function sessionConsent(session){
  if(!session?.ai?.consent?.required)return '';
  return `<div class="panel consent-panel"><p>AI 연결 모드로 바뀌었어요. 이 대화를 AI로 이어 가려면 먼저 확인해 주세요.</p>${consentBox(session.ai.consent.relay)}${button('consent-give','동의하고 이어 가기','primary',consentGiven()?'':'disabled')}</div>`;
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
    <section class="support-chat" aria-label="다온과 이야기하기">
      <p class="hint">${escape(crisis.supportGuide)}</p>
      ${log.length?`<div class="messages">${log.map(item=>`<div class="message-row ${item.speaker==='user'?'user':'assistant'}"><div class="message-body"><span class="message-label">${item.speaker==='user'?'나':'다온'}</span><div class="bubble">${escape(item.text)}</div></div></div>`).join('')}</div>`:''}
      <div class="composer"><textarea id="support" rows="1" aria-label="다온에게 이야기하기" placeholder="지금 마음을 적어 주세요">${escape(supportDraft)}</textarea>${button('support','보내기','primary',supportDraft.trim()?'':'disabled')}</div>
    </section>
    ${crisis.canResume?button('support-resume','다시 시작하기','secondary'):''}`;
}
const careNotice=session=>session.ai?.safety?.careNotice?`<p class="care-notice" role="note">${escape(session.ai.safety.careNotice)}</p>`:'';
function sessionCard(session, featured = false) {
  const completed = session.status === 'completed';
  const sessionAttribute = `data-session="${escape(session.sessionId)}"`;
  const preview = session.initialConcern?.trim();
  const index = completed ? journey.length - 1 : journey.indexOf(session.currentStep);
  const stageLabel = index >= 0 ? `${index + 1}/${journey.length} · ${stageNames[index]}` : '단계 확인 필요';
  return `<article data-card-id="${escape(session.sessionId)}" class="card session-card${featured ? ' featured-session' : ''}">
    <div class="card-heading">
      <h3 class="session-title">${escape(session.title)}</h3>
      <span class="badge${completed ? ' done' : ''}">${completed ? '완료' : '진행 중'}</span>
    </div>
    <div class="stage-progress"><span>${escape(stageLabel)}</span>
      <div class="stage-track" aria-hidden="true">${journey.map((_, i) => `<i class="${i < index || completed ? 'passed' : i === index ? 'current' : ''}"></i>`).join('')}</div>
    </div>
    ${!featured && preview && preview !== session.title.trim() ? `<p class="hint session-preview">${escape(preview)}</p>` : ''}
    <div class="session-actions">
      ${button('open', completed ? '대화와 피드백 보기' : '이어서 대화하기 →', featured ? 'secondary' : 'small secondary', sessionAttribute)}
      ${completed ? button('report','상담 전 리포트','small text',sessionAttribute) : ''}
      ${button('delete-session','삭제','small text delete-session',sessionAttribute)}
    </div>
  </article>`;
}

function homeContent() {
  const latest = sessions.find(session => session.status === 'in_progress');
  const history = sessions.filter(session => session !== latest);
  return `<div class="home-hero">
      <div class="home-hero-copy">
        <h2>하고 싶은 말을<br>함께 준비해요</h2>
        <p>마음에 남은 이야기를<br>천천히 꺼내 보세요.</p>
      </div>
      <img src="${speakingCharacter.still}" alt="" width="448" height="448">
      ${button('new','+ 새 대화','primary')}
    </div>
    ${latest ? `<div class="home-group"><h2>이어서 하기</h2>${sessionCard(latest, true)}</div>` : ''}
    <div class="home-group">
      <h2>대화 기록</h2>
      ${history.length ? `<div class="session-list">${history.map(session => sessionCard(session)).join('')}</div>`
        : `<div class="empty">${latest ? '이전 대화가 아직 없어요.' : '첫 대화를 시작하면 여기에 기록이 쌓여요.'}</div>`}
    </div>`;
}

function authContent(signup) {
  return `<div class="auth-welcome">
    <div>
      <span class="auth-brand">다온 AI</span>
      <h2>${signup ? '함께 시작해 볼까요?' : '다시 만나서 반가워요'}</h2>
      <p>${signup ? '계정을 만들고 내 이야기를 시작해요.' : '로그인하고 나의 대화를 이어가세요.'}</p>
    </div>
    <img src="${speakingCharacter.still}" alt="" width="448" height="448">
  </div>
  <form id="auth-form">
    ${signup ? input('name','이름','text','','이름을 입력해 주세요','name') : ''}
    ${input('email','이메일','email','','이메일을 입력해 주세요','email')}
    ${input('password','비밀번호','password','',signup ? `${config.passwordMinLength || 8}자 이상 입력해 주세요` : '비밀번호를 입력해 주세요', signup ? 'new-password' : 'current-password')}
    ${signup ? input('passwordConfirmation','비밀번호 확인','password','','비밀번호를 다시 입력해 주세요','new-password') : ''}
  </form>
  <div class="actions auth-actions">
    <button type="submit" form="auth-form" class="primary">${signup ? '회원가입' : '로그인'}</button>
    ${go(signup ? 'login' : 'signup',signup ? '이미 계정이 있나요? 로그인' : '처음이신가요? 회원가입','text')}
  </div>`;
}

function mainTabs() {
  return `<nav class="main-tabs" aria-label="주요 메뉴">${[['home', '나의 대화', 'chat'], ['me', '마이페이지', 'person']]
    .map(([target, label, icon]) => `<button type="button" data-go="${target}"${screen === target ? ' aria-current="page"' : ''}>
      <span class="tab-icon tab-${icon}" aria-hidden="true"></span><span>${label}</span>
    </button>`).join('')}</nav>`;
}
function clarificationContent(session, alerts, saveStatus, modeBadge) {
  const { messages, answeredQuestionCount: count } = session.clarification;
  const lastMessage = messages.at(-1);
  const needsQuestion = !lastMessage || lastMessage.role === 'user';
  const answer = drafts.clarification?.answer || '';

  return `<div class="clarification-log" role="region" aria-label="상황 정리 대화" tabindex="0"
      data-session="${escape(session.sessionId)}" data-last-message="${escape(lastMessage?.id)}">
      <div class="panel situation-panel"><h2 class="session-title">${escape(session.title)}</h2></div>
      ${guide()}
      ${careNotice(session)}
      ${modeBadge}
      ${renderMessages(messages)}
      ${lastMessage?.kind === 'summary_offer' && count >= 3 ? `<div class="offer-actions">${button('summarize','네, 정리해 주세요','small secondary')}<p class="hint">더 이야기하고 싶으면 아래에 이어서 적어 주세요.</p></div>` : ''}
      ${alerts}
      ${needsQuestion ? button('question',messages.length ? '다음 질문 받기' : '첫 질문 받기','secondary') : ''}
      ${session.summary || session.summaryCandidate ? go('summary','저장한 요약 보기','secondary') : ''}
    </div>
    <div class="clarification-dock" role="group" aria-label="답변 입력과 정리">
      ${saveStatus}
      <div class="clarification-tools">
        <p class="count"><strong>저장한 답변 ${count}개</strong>${count < 3 ? '<br>3개부터 정리할 수 있어요' : ''}</p>
        ${button('summarize','정리하기','primary',count < 3 ? 'disabled' : '')}
      </div>
      <div class="composer">
        <textarea id="answer" aria-label="상황 정리 답변" rows="1" placeholder="답변을 입력하세요" ${needsQuestion ? 'disabled' : ''}>${escape(answer)}</textarea>
        ${button('answer','↑','',`${needsQuestion || !answer.trim() ? 'disabled ' : ''}aria-label="답변 보내기"`)}
      </div>
    </div>`;
}

function feedbackContent(session, alerts, saveStatus, modeBadge) {
  return `<div class="feedback-content" role="region" aria-label="다온 코치의 피드백" tabindex="0">
      ${alerts}
      <div id="feedback-coach"></div>
      <p class="hint feedback-note">연습 대화에서 살펴본 가능성이에요. 실제 상대의 마음은 직접 물어볼 수 있어요.</p>
      ${modeBadge}
      ${saveStatus}
    </div>
    <div class="feedback-dock">
      <div class="coach-topics" role="group" aria-label="피드백 항목" hidden></div>
      <div class="feedback-actions">
        ${go('transcript','대화 전체 돌아보기')}
        ${session.status === 'completed' ? go('home','홈 화면 가기','primary') : button('complete','돌아보기 마치기','primary')}
      </div>
    </div>`;
}

const practiceGoal = () => practiceChoice.custom.trim() || practiceChoice.goal;

function practiceSetupContent(session, alerts, saveStatus, modeBadge) {
  const setup = session.ai?.setup, previous = session.ai?.practice;
  let body = `<div class="panel"><p>확인한 요약으로 연습 목표를 제안받아요.</p>${button('goals','연습 목표 제안 받기','secondary')}</div>`;
  if (setup) {
    const options = setup.alternativeOnly
      ? setup.alternativeGoals.map(text => ({text, partner:'trusted', label:text}))
      : [...setup.goals.map(text => ({text, partner:'original', label:text})),
        {text:setup.alternativeGoals[0], partner:'trusted', label:`${setup.partnerLabel} 대신 믿을 만한 사람에게 털어놓는 연습 하기`}];
    const note = setup.alternativeOnly
      ? '이야기해 주신 상황에서는 원래 상대 대신, 믿을 만한 사람에게 털어놓는 연습을 할 수 있어요.'
      : `${setup.partnerLabel}에게 말로 할 수 있는 목표를 하나 골라 주세요. 다온이 ${setup.partnerLabel} 역할을 맡아요.`;
    const chosen = option => !practiceChoice.custom.trim() && practiceChoice.goal === option.text && practiceChoice.partner === option.partner;
    body = `<section class="setup-card" aria-labelledby="setup-title">
      <h2 id="setup-title">무엇을 연습해 볼까요?</h2>
      <p class="hint">${escape(note)}</p>
      <div class="goal-options" role="group" aria-label="연습 목표 후보">${options.map(option =>
        `<button type="button" class="goal-option" data-action="pick-goal" data-goal="${escape(option.text)}" data-partner="${option.partner}" aria-pressed="${chosen(option)}">${escape(option.label)}</button>`).join('')}</div>
      <label class="field" for="goal-custom">직접 쓰기<textarea id="goal-custom" rows="2" maxlength="100" placeholder="예: 다음 약속은 미리 알려 달라고 부탁하기">${escape(practiceChoice.custom)}</textarea></label>
      <div class="difficulty"><span id="difficulty-label">상대 난이도</span><div class="chips" role="group" aria-labelledby="difficulty-label">${[['easy','쉬움'],['normal','보통'],['hard','어려움']].map(([value, label]) =>
        `<button type="button" class="chip" data-action="pick-difficulty" data-difficulty="${value}" aria-pressed="${practiceChoice.difficulty === value}">${label}</button>`).join('')}</div></div>
    </section>`;
  }
  return `<div class="clarification-log practice-log practice-setup" role="region" aria-label="연습 준비" tabindex="0"
      data-session="${escape(session.sessionId)}" data-last-message="setup">
      <details class="panel practice-situation"><summary>연습 상황</summary><p>${escape(session.practice.summarySnapshot?.event || session.title)}</p></details>
      ${previous?.ended ? `<p class="hint">지난 연습 · ${escape(previous.endedLabel || '')}</p>` : ''}
      ${modeBadge}
      ${body}
      ${alerts}
    </div>
    <div class="clarification-dock practice-controls">
      ${saveStatus}
      ${setup ? button('practice-setup', previous ? '이 목표로 다시 연습하기' : '이 목표로 연습 시작하기', 'primary', practiceGoal() ? '' : 'disabled') : ''}
    </div>`;
}

function practiceContent(session, draft, alerts, saveStatus, modeBadge) {
  const practice = session.ai?.practice;
  // 목표를 고르기 전, 요약이 바뀐 뒤, 안전 확인으로 멈춘 뒤에는 연습 준비부터 한다.
  if (!practice || restartPractice || practice.ended === 'safety_stop') return practiceSetupContent(session, alerts, saveStatus, modeBadge);
  const messages = session.practice.messages;
  const awaitingReply = messages.at(-1)?.role === 'user';
  const closed = Boolean(practice.ended);
  return `<div class="clarification-log practice-log" role="region" aria-label="${escape(practice.roleLabel)} 역할의 다온이와 대화" tabindex="0"
      data-session="${escape(session.sessionId)}" data-last-message="${escape(messages.at(-1)?.id)}">
      <details class="panel practice-situation"><summary>연습 상황 · ${escape(practice.goal)}</summary><p>${escape(practice.scene)}</p><p>${escape(session.practice.summarySnapshot?.event || session.title)}</p></details>
      <div class="practice-meta"><span class="role-badge">${escape(practice.badge)}</span><span>상대 · ${escape(practice.emotionLabel)}</span><span>${practice.turnCount}/${practice.maxTurns}회 · ${escape(practice.difficultyLabel)}</span></div>
      ${careNotice(session)}
      ${modeBadge}
      ${renderMessages(messages)}
      ${awaitingReply ? button('reply','응답 다시 받기','small secondary practice-retry') : ''}
      ${closed ? `<div class="panel practice-ended"><p>${escape(practice.endedLabel)} · 이번 연습을 마쳤어요. 위의 '연습 마치기'로 돌아보거나 다시 연습할 수 있어요.</p>${button('practice-restart','다시 연습하기','small secondary')}</div>` : ''}
      ${alerts}
    </div>
    <div class="clarification-dock practice-controls">
      ${saveStatus}
      ${practice.hint && !closed ? `<div class="hint-box" role="note"><span>힌트</span><p>${escape(practice.hint)}</p>${button('hint-use','입력창에 넣기','small text')}</div>` : ''}
      ${closed ? '' : `<div class="practice-tools">${button('hint','막히면 힌트 받기','small text', awaitingReply ? 'disabled' : '')}</div>`}
      <div class="composer"><textarea id="message" rows="1" aria-label="${escape(practice.roleLabel)}에게 보낼 메시지" placeholder="${escape(practice.roleLabel)}에게 메시지 입력" ${awaitingReply || closed ? 'disabled' : ''}>${escape(draft.message || '')}</textarea>
        ${button('message','보내기','primary', !draft.message?.trim() || awaitingReply || closed ? 'disabled' : '')}</div>
    </div>`;
}

function content(){
  const s=active,d=drafts[screen]||{};
  const candidatePending=s?.summaryCandidate&&!s.summaryCandidate.confirmedRevision;
  if(screen==='home')return homeContent();
  if (screen === 'login' || screen === 'signup') return authContent(screen === 'signup');
  if (screen === 'concern') return `<div class="intro"><h2>어떤 일이 있었나요?</h2></div>
    ${guide()}
    <label class="field" for="concern">나의 이야기<textarea id="concern" rows="5" placeholder="어떤 일이 있었는지 편하게 적어 주세요.">${escape(concern)}</textarea></label>
    ${config.consentRequired ? `<p class="hint">실명 대신 '팀장님', '친구'처럼 관계로 적어 주세요.</p>${consentBox(config.relay)}` : ''}
    <div class="actions">${button('create','이야기 시작하기','primary',!concern.trim() || (config.consentRequired && !consentGiven()) ? 'disabled' : '')}</div>`;
  if (screen === 'summary') {
    const values = summaryValues();
    return `<div class="intro"><h2>이렇게 정리해 봤어요</h2><p class="hint">내 마음과 다른 부분은 직접 고칠 수 있어요.</p></div>
      ${candidatePending && s.summary ? button('candidate','새 요약 제안 확인하기','secondary') : ''}
      ${Object.entries(summaryLabels).map(([key,label])=>`<label class="field summary-field" for="summary-${key}">
        <span class="field-label">${label}<small>${s.summary ? '사용자 확인' : 'AI 제안'}</small></span>
        <textarea id="summary-${key}" data-summary="${key}" rows="2">${escape(values[key] || '')}</textarea>
      </label>`).join('')}
      <div class="actions">
        ${button('practice-start','AI와 대화 연습하기','primary')}
        <div class="action-row">${button('summary-save','수정 내용 저장하기','secondary')}${go('clarification','조금 더 이야기하기','secondary')}</div>
      </div>`;
  }
  if (screen === 'transcript') {
    const completed = s.status === 'completed';
    return `<div class="transcript">${renderMessages(s.practice.messages)}</div>
      <div class="actions">${go(completed ? 'feedback' : 'reflection', completed ? '피드백으로' : '돌아보기로', 'secondary')}</div>`;
  }
  if (screen === 'reflection') {
    const turns = s.practice.messages.filter(message => message.role === 'user');
    return `<div class="reflection-note">
      <div class="reflection-recap">
        <div class="reflection-meta">
          <span>${turns.length ? `내 마지막 메시지 · 총 ${turns.length}개` : '아직 보낸 메시지가 없어요.'}</span>
          ${go('transcript','대화 전체 돌아보기','small text')}
        </div>
        ${turns.length ? `<blockquote>${escape(turns.at(-1).content)}</blockquote>` : ''}
      </div>
      <h2><label for="thought">연습을 마치고<br>어떤 생각이 남았나요?</label></h2>
      <textarea id="thought" rows="4" placeholder="기억에 남는 말이나 다음에 해 보고 싶은 말을 적어 보세요.">${escape(d.thought ?? s.reflection.thought)}</textarea>
    </div>
    <div class="actions">${button('feedback','피드백 보기','primary')}</div>`;
  }
  if (screen === 'me') return `<div class="card profile-card">
    <span class="profile-avatar" aria-hidden="true">나</span>
    <div><h2>${escape(account.name)}</h2><p class="hint">${escape(account.email)}</p></div>
  </div>
  <div class="home-group"><h2>계정 설정</h2>
    <div class="settings-list">
      ${go('profile','계정 정보 수정')}${go('password','비밀번호 변경')}${go('logout','로그아웃')}
    </div>
    ${go('withdrawal','회원 탈퇴','text danger')}
  </div>`;
  if(screen==='profile')return `<div class="intro"><h2>계정 정보를 수정해요</h2><p class="hint">이름과 이메일을 확인해 주세요.</p></div><form id="profile-form">${input('name','이름','text',account.name,'','name')}${input('email','이메일','email',account.email,'','email')}</form><div class="actions">${button('profile-save','수정 내용 저장하기','primary')}</div>`;
  if(screen==='password')return `<div class="intro"><h2>비밀번호를 변경해요</h2></div><form id="password-form">${input('currentPassword','현재 비밀번호','password','','','current-password')}${input('newPassword','새 비밀번호','password','',`${config.passwordMinLength||8}자 이상`,'new-password')}${input('passwordConfirmation','새 비밀번호 확인','password','','','new-password')}</form><div class="actions">${button('password-save','비밀번호 변경하기','primary')}</div>`;
  if(screen==='logout')return `<div class="intro"><h2>로그아웃할까요?</h2><p class="hint">저장한 대화는 다음 로그인 후 이어볼 수 있어요.</p></div><div class="actions">${go('me','취소')}${button('logout','로그아웃','primary')}</div>`;
  if(screen==='withdrawal')return `<div class="intro"><h2>회원 탈퇴를 진행할까요?</h2><p class="hint">탈퇴하면 계정과 이 계정에 저장한 대화, 요약, 돌아보기, 피드백을 삭제해요. 삭제 후에는 복구할 수 없어요.</p></div><p class="hint">외부 AI에 이미 전달된 데이터와 백업은 별도 보존 정책이 적용될 수 있어요.</p><div class="actions">${go('me','취소')}${button('withdraw','탈퇴 계속하기','danger')}</div>`;
  if(screen==='report')return reportEditor.content();
  return '';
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
  const hasTabs = account && ['home','me'].includes(screen);
  app.classList.toggle('has-main-tabs', Boolean(hasTabs));
  const showBack = !['home','login'].includes(screen) && (screen !== 'me' || trail.at(-1) !== 'home');
  const showMenu = account && ['summary','practice','reflection','feedback','transcript','report'].includes(screen);
  const screenStyle = crisis ? 'crisis-screen' : ({
    home:'home-screen', login:'auth-screen', signup:'auth-screen',
    practice:'clarification-screen practice-screen', clarification:'clarification-screen', feedback:'feedback-screen', reflection:'reflection-screen',
  })[screen] || '';
  const saveStatus = '<div id="save-status" class="save-status" role="status" aria-live="polite"></div>';
  const modeBadge = steps.includes(screen) ? `<span class="mode">${mode()}</span>` : '';
  const pending = active?.pendingOperation && steps.includes(screen)
    ? `<div class="panel"><p>이전 AI 요청의 처리 상태를 확인해 주세요. 자동으로 다시 실행하지 않아요.</p>${button('reload-session','기록 다시 열기','small')}${button('operation-reset','60초 이상 중단된 작업 해제','small')}</div>`
    : '';
  const error = `${errorCrisis ? crisisCard(errorCrisis) : ''}<p id="error" class="error" role="alert">${escape(errorMessage)}</p>${active && errorMessage ? button('reload-session','최신 기록 다시 열기','small') : ''}`;
  const consentPanel = active && steps.includes(screen) ? sessionConsent(active) : '';
  const readOnly = active?.status === 'completed' && ['feedback','transcript'].includes(screen)
    ? '<p class="readonly">완료한 대화 · 저장된 기록을 보고 있어요.</p>' : '';
  app.innerHTML = `<header class="header">
      ${showBack ? button('back','‹','back','aria-label="뒤로 가기"') : ''}
      <h1>${names[screen]}</h1>
      ${isPractice ? button('practice-finish','연습 마치기','small text') : ''}
      ${showMenu ? button('menu','···','menu-button',`aria-label="더보기 메뉴" aria-expanded="${menuOpen}"`) : ''}
      ${menuOpen ? `<nav class="menu" id="menu" aria-label="더보기">${go('home','홈 화면 가기')}${go('me','마이페이지 설정')}</nav>` : ''}
    </header>
    <section class="screen ${screenStyle}" aria-busy="${busy}"${hasTabs ? ' aria-label="본문" tabindex="0"' : ''}>
      ${isClarification ? clarificationContent(active, consentPanel + pending + error, saveStatus, modeBadge)
        : isPractice ? practiceContent(active, drafts.practice || {}, consentPanel + pending + error, saveStatus, modeBadge)
        : isFeedback ? feedbackContent(active, consentPanel + pending + readOnly + error, saveStatus, modeBadge)
        : crisis ? crisisContent(active) + error
        : consentPanel + pending + readOnly + content() + error + modeBadge}
    </section>
    ${isClarification || isPractice || isFeedback ? '' : saveStatus}
    ${hasTabs ? mainTabs() : ''}`;
  app.querySelectorAll('form').forEach(form=>form.addEventListener('submit',event=>{event.preventDefault();run(()=>act(screen==='signup'||screen==='login'?'auth':screen==='profile'?'profile-save':'password-save'));}));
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
}
function formData(id){const form=document.getElementById(id);return form.reportValidity()?Object.fromEntries(new FormData(form)):null;}
async function openSession(id){await saveDraft(true);setActive(await api(`/sessions/${encodeURIComponent(id)}`),true);trail.push(screen);screen=active.status==='completed'?'feedback':active.currentStep;errorMessage=active.lastError?.message||'';route();render();}
async function act(action,target){
  if(action==='operation-reset'){await command('operations/reset');return;}
  if(action==='reload-session'){const dirty=steps.includes(screen)&&JSON.stringify(active.drafts[screen]||{})!==JSON.stringify(drafts[screen]||{});if(dirty&&!window.confirm('작성 중인 입력을 버리고 서버의 최신 기록을 불러올까요? 필요한 내용은 먼저 복사해 주세요.'))return;setActive(await api(`/sessions/${active.sessionId}`),true);return;}
  if(action==='menu'){menuOpen=!menuOpen;render();return;}
  if(action==='back'){if(menuOpen){menuOpen=false;render();return;}if(!trail.length&&!account){history.back();return;}const destination=screen==='concern'?'home':trail.pop()||(account?'home':'login');if(screen==='concern'){concern='';creationKey=null;}await navigate(destination,false);return;}
  if(action==='auth'){const data=formData('auth-form');if(!data)return;if(screen==='signup'&&data.password!==data.passwordConfirmation)throw new Error('비밀번호 확인이 일치하지 않아요.');account=await api(`/auth/${screen==='signup'?'sign-up':'login'}`,data);forms={};active=null;drafts={};await navigate('home');return;}
  if(action==='new'){concern='';creationKey=null;await navigate('concern');active=null;drafts={};return;}
  if(action==='open'){await openSession(target.dataset.session);return;}
  if(action==='report'){
    const selected = await api('/sessions/' + encodeURIComponent(target.dataset.session));
    setActive(selected, true); reportEditor.open(selected); await navigate('report'); return;
  }
  if(action.startsWith('report-')) { await reportEditor.act(action,active); return; }
  if(action==='create'){if(!concern.trim())return;if(config.consentRequired&&!consentGiven())throw new Error('시작하려면 두 가지 안내를 확인하고 동의해 주세요.');creationKey||=key();setActive(await api('/sessions',{initialConcern:concern,...(config.consentRequired?consentPayload():{})},'POST',creationKey),true);creationKey=null;consentDraft=freshConsent();drafts={};trail.push('home');screen='clarification';route();await command('clarification/questions');return;}
  if(action==='consent-give'){await command('consent',consentPayload());consentDraft=freshConsent();return;}
  if(action==='support'){const value=supportDraft;if(!value.trim())return;await command('support/messages',{content:value});supportDraft='';return;}
  if(action==='support-resume'){await command('support/resume');return;}
  if(action==='save-draft'){await saveDraft(true);return;}
  if(action==='question'){await saveDraft(true);await command('clarification/questions');return;}
  if(action==='answer'){const value=drafts.clarification?.answer;if(!value?.trim())return;await saveDraft(true);await command('clarification/answers',{content:value,questionId:active.clarification.messages.at(-1).id});drafts.clarification={answer:''};await command('clarification/questions');return;}
  if(action==='summarize'){await saveDraft(true);await command('summary/generations');if(active.currentStep!=='summary')return;drafts.summary=structuredClone(active.drafts.summary||{});trail.push(screen);screen='summary';route();return;}
  if(action==='candidate'){const candidate=active.summaryCandidate,preview=Object.entries(summaryLabels).map(([k,label])=>`${label}\n${candidate[k]}`).join('\n\n');if(window.confirm(preview+'\n\n이 제안을 편집 칸에 적용할까요? 저장한 요약은 저장 버튼을 누를 때 변경돼요.')){drafts.summary=Object.fromEntries(Object.keys(summaryLabels).map(k=>[k,candidate[k]]));await saveDraft(true);}return;}
  if(action==='summary-save'||action==='practice-start'){await saveDraft(true);const value=summaryValues();await command('summary',Object.fromEntries(Object.keys(summaryLabels).map(k=>[k,value[k]||''])),'PUT');drafts.summary=structuredClone(active.drafts.summary);saveNote='확인한 요약을 저장했어요.';if(action==='practice-start'){restartPractice=false;practiceChoice=freshChoice();await command('practice/start');trail.push('summary');screen='practice';route();}return;}
  if(action==='goals'){await command('practice/start');return;}
  if(action==='pick-goal'){practiceChoice={...practiceChoice,goal:target.dataset.goal,partner:target.dataset.partner,custom:''};return;}
  if(action==='pick-difficulty'){practiceChoice.difficulty=target.dataset.difficulty;return;}
  if(action==='practice-setup'){const custom=practiceChoice.custom.trim(),goal=custom||practiceChoice.goal;if(!goal)throw new Error('연습 목표를 하나 골라 주세요.');
    const partner=custom?(active.ai?.setup?.alternativeOnly?'trusted':'original'):practiceChoice.partner;
    await command('practice/setup',{goal,difficulty:practiceChoice.difficulty,partner});restartPractice=false;practiceChoice=freshChoice();return;}
  if(action==='practice-restart'){restartPractice=true;practiceChoice=freshChoice();return;}
  if(action==='hint'){await saveDraft(true);await command('practice/hints');return;}
  if(action==='hint-use'){const hint=active.ai?.practice?.hint;if(hint){drafts.practice={...(drafts.practice||{}),message:hint};saveNote='입력 변경 · 아직 저장 전';}return;}
  if(action==='message'){const value=drafts.practice?.message;if(!value?.trim())return;await saveDraft(true);try{await command('practice/messages',{content:value});drafts.practice={message:''};}catch(error){if(error.saved)drafts.practice={message:''};throw error;}return;}
  if(action==='reply'){await command('practice/replies');return;}
  if(action==='practice-finish'){await saveDraft(true);await command('practice/finish');trail.push(screen);screen='reflection';route();return;}
  if(action==='feedback'){await saveDraft(true);await command('reflection',{thought:drafts.reflection?.thought??active.reflection.thought},'PUT');await command('feedback/generations');trail.push(screen);screen='feedback';route();return;}
  if(action==='complete'){await command('complete');await navigate('home');return;}
  if(action==='profile-save'){const data=formData('profile-form');if(data){account=await api('/me',data,'PATCH');forms.profile={};await navigate('me');}return;}
  if(action==='password-save'){const data=formData('password-form');if(data){await api('/me/password',data);forms.password={};await navigate('me');}return;}
  if(action==='logout'){await api('/auth/logout',{});account=null;active=null;drafts={};forms={};sessions=[];trail=[];screen='login';route();return;}
  if(action==='withdraw'){if(!window.confirm('최종 확인\n이 계정과 저장한 모든 대화를 삭제하고 탈퇴할까요?'))return;await api('/me',{confirmation:'DELETE'},'DELETE');account=null;active=null;drafts={};forms={};sessions=[];trail=[];screen='login';route();}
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
    log.insertAdjacentHTML('beforeend',`<p class="hint practice-typing" role="status">${role ? `${escape(role)} 역할의 ` : ''}다온이가 답장을 쓰고 있어요…</p>`);
    log.scrollTop = log.scrollHeight;
  } else if (waitingForQuestion) {
    const log = section.querySelector('.clarification-log');
    section.querySelector('#answer').readOnly = true;
    log.insertAdjacentHTML('beforeend','<p class="hint clarification-wait" role="status">다음 질문을 준비하고 있어요.</p>');
    log.scrollTop = log.scrollHeight;
  } else {
    section?.insertAdjacentHTML('beforeend','<div class="busy-overlay" role="status" aria-live="polite"><div class="busy-card"><img src="/image.png" alt=""><strong>잠시만 기다려 주세요</strong><span>요청을 처리하고 있어요</span><span class="loading-dots" aria-hidden="true"><i></i><i></i><i></i></span></div></div>');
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
  confirmDelete.textContent = '삭제 중…';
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
    confirmDelete.textContent = '삭제하기';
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
  if(!drafts[screen])drafts[screen]=screen==='summary'?Object.fromEntries(Object.keys(summaryLabels).map(k=>[k,summaryValues()[k]||''])):{};drafts[screen][field]=node.value;
  const send=app.querySelector(`[data-action="${node.id==='answer'?'answer':'message'}"]`);if(send&&['answer','message'].includes(node.id))send.disabled=!node.value.trim();
  saveNote='입력 변경 · 아직 저장 전';updateSaveStatus();clearTimeout(saveTimer);if(!autoSavePaused)saveTimer=setTimeout(()=>saveDraft().catch(error=>{errorMessage=error.message;const alert=document.getElementById('error');if(alert)alert.textContent=errorMessage;}),800);
});
app.addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing&&['answer','message','support'].includes(event.target.id)){event.preventDefault();run(()=>act(event.target.id),event.target.id);}});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&menuOpen){menuOpen=false;render();}});
document.addEventListener('click',event=>{if(menuOpen&&!event.target.closest('#menu')&&!event.target.closest('[data-action="menu"]')){menuOpen=false;render();}});
window.addEventListener('beforeunload',event=>{if(active&&steps.includes(screen)&&JSON.stringify(active.drafts[screen]||{})!==JSON.stringify(drafts[screen]||{})){event.preventDefault();event.returnValue='';}});
window.addEventListener('pagehide',()=>{clearTimeout(saveTimer);if(!active||active.status==='completed'||!steps.includes(screen)||autoSavePaused)return;if(JSON.stringify(active.drafts[screen]||{})===JSON.stringify(drafts[screen]||{}))return;
  fetch(`/api/v1/sessions/${active.sessionId}/state`,{method:'PATCH',credentials:'same-origin',keepalive:true,headers:{'Content-Type':'application/json','X-Daon-Request':'1'},body:JSON.stringify({step:screen,draft:drafts[screen]||{},expectedVersion:active.version})}).catch(()=>{});
});
(async()=>{try{config=await api('/config');account=await api('/me');sessions=await api('/sessions');const match=location.hash.match(/^#session\/([a-zA-Z0-9-]+)\//);if(match){setActive(await api(`/sessions/${match[1]}`),true);if(location.hash.endsWith('/report') && active.status==='completed'){reportEditor.open(active);screen='report';}else screen=active.status==='completed'?'feedback':active.currentStep;}else screen='home';}catch(error){screen='login';if(error.code!=='AUTH_REQUIRED')errorMessage=error.message;}route();render();})();
