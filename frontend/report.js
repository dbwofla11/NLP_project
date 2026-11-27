'use strict';

// Drafts live only in the open page until the user saves the checked Korean report ('리포트 작성 완료').
// 초안은 화면 언어로 만든다. 한국어가 아닌 초안은 사용자가 확인한 뒤 상담사에게 보낼 한국어본을 만들어
// 다시 확인하고, 내보내는 노트와 저장하는 리포트는 언제나 한국어 제목과 한국어 글이다. 저장할 때마다 버전이
// 올라가고, 저장한 리포트가 있는 대화만 상담을 신청할 수 있다(상담사는 제출 당시 버전을 본다).
const reportEditor = (() => {
  const sourceKeys = ['event', 'feelings', 'unknowns', 'wishes'];
  const sectionKeys = ['focus', 'events', 'experience', 'unknowns', 'desired_support'];
  const KOREAN_EXPORT = {
    title: '상담 전 준비 노트',
    fileName: '다온-상담-준비-노트.txt',
    translated: '※ 영어로 작성하고 확인한 내용을 AI가 한국어로 옮겼어요. 표현이 원문과 다를 수 있어요.',
  };
  let source, addition, includeAddition, note, approved, notice, draftLanguage, korean, koreanApproved, koreanMode;
  let saved, view, application;

  // saved: 이 대화에 저장한 리포트(최신 버전). 있으면 저장본 보기부터 연다.
  function open(session, savedReport = null) {
    source = Object.fromEntries(sourceKeys.map(key => [key, session.summary?.[key] || '']));
    addition = ''; includeAddition = false; note = null; approved = false; notice = '';
    draftLanguage = null; korean = null; koreanApproved = false; koreanMode = null;
    saved = savedReport; view = Boolean(savedReport); application = session.counseling?.application || null;
  }

  const heading = (key, language) => key.startsWith('addition')
    ? t('report.additionHeading', {}, language) : t('report.heading.' + key, {}, language);
  const needsKorean = () => draftLanguage !== 'ko';

  function field(key, label, value, attribute = 'data-report-field', extra = '') {
    return `<label class="field">${escape(label)}<textarea rows="2" ${attribute}="${escape(key)}"${extra}>${escape(value)}</textarea></label>`;
  }

  function sourceContent() {
    return `<div class="intro"><h2>${t('report.sourceTitle')}</h2><p>${t('report.sourceHint')}</p></div>
      ${sourceKeys.map(key => field(key, t('report.source.' + key), source[key])).join('')}
      <label class="report-check"><input type="checkbox" data-report-extra ${includeAddition ? 'checked' : ''}>${t('report.includeAddition')}</label>
      <div id="report-addition" ${includeAddition ? '' : 'hidden'}>${field('addition', t('report.additionHeading'), addition)}</div>
      <p class="hint">${config.aiMode === 'ai' ? t('report.aiHint') : t('report.demoHint')}</p>
      ${i18n.lang() === 'ko' ? '' : `<p class="hint">${t('report.koreanNote')}</p>`}
      ${button('report-generate', t('report.generate'), 'primary')}`;
  }

  function exportButtons(ready) {
    return `<div class="action-row">${button('report-copy', t('report.copy'), 'secondary', ready ? '' : 'disabled')}
      ${button('report-download', t('report.download'), 'secondary', ready ? '' : 'disabled')}</div>`;
  }

  // 한국어 본문을 검토한 뒤 저장하면 상담을 신청할 수 있는 리포트가 된다.
  function saveButton(ready) {
    return `${button('report-save', t('report.save'), 'primary', ready ? '' : 'disabled')}${exportButtons(ready)}`;
  }

  function draftContent() {
    const foreign = needsKorean();
    return `<div class="intro"><h2>${t('report.title')}</h2><p>${foreign ? t('report.draftHintForeign') : t('report.draftHint')}</p></div>
      ${note.map((item, i) => field(String(i), heading(item.key), item.text)).join('')}
      <label class="report-check"><input type="checkbox" data-report-confirm ${approved ? 'checked' : ''}>${foreign ? t('report.confirmDraft') : t('report.confirm')}</label>
      <div class="actions">${foreign ? button('report-translate', t('report.makeKorean'), 'primary', approved ? '' : 'disabled') : saveButton(approved)}
        ${go('home', t('common.home'), 'text')}</div>${foreign ? '' : `<p class="hint">${t('report.saveHint')}</p>`}<p class="hint" role="status">${escape(notice)}</p>`;
  }

  // 상담사에게 갈 한국어본. 제목은 한국어로, 내가 쓴 글을 옆에 두고 뜻을 맞춰 볼 수 있게 한다.
  function koreanContent() {
    return `<div class="intro"><h2>${t('report.koreanTitle')}</h2><p>${t('report.koreanHint')}</p>
      ${koreanMode === 'demo' ? `<p class="hint report-notice" role="note">${t('report.demoNotTranslated')}</p>` : ''}</div>
      ${korean.map((item, i) => `<div class="report-korean">${field(String(i), heading(item.key, 'ko'), item.text, 'data-report-korean', ' lang="ko"')}
        <p class="hint report-original"><span>${t('report.original')}</span>${escape(item.original)}</p></div>`).join('')}
      <label class="report-check"><input type="checkbox" data-report-korean-confirm ${koreanApproved ? 'checked' : ''}>${t('report.confirmKorean')}</label>
      <div class="actions">${saveButton(koreanApproved)}
        ${button('report-edit-draft', t('report.backToDraft'), 'secondary')}
        ${go('home', t('common.home'), 'text')}</div><p class="hint">${t('report.saveHint')}</p><p class="hint" role="status">${escape(notice)}</p>`;
  }

  // 저장한 리포트: 상담사에게 전달될 한국어 본문. 신청 전이면 여기서도 상담을 신청할 수 있다.
  function savedContent() {
    return `<div class="intro"><h2>${t('report.viewTitle')}</h2><p class="hint">${escape(t('report.viewHint', {version: saved.version, date: formatDate(saved.savedAt)}))}</p></div>
      ${application ? `<p class="card-status">${escape(t('card.applied', {center: application.centerName}))}<br>${escape(t('card.appliedOn', {date: formatDate(application.submittedAt)}))}</p>` : ''}
      ${reportPreview(saved)}
      <div class="actions">${application ? '' : button('report-apply', t('card.apply'), 'primary')}
        ${exportButtons(true)}
        ${button('report-edit', t('report.edit'), 'secondary')}
        ${button('report-restart', t('report.restart'), 'text')}
        ${go('home', t('common.home'), 'text')}</div><p class="hint" role="status">${escape(notice)}</p>`;
  }

  function content() {
    return view && saved ? savedContent() : !note ? sourceContent() : korean ? koreanContent() : draftContent();
  }

  function clearStatus(confirmAttribute) {
    notice = '';
    const box = app.querySelector(`[${confirmAttribute}]`);
    if (box) box.checked = false;
    const status = app.querySelector('.screen p[role="status"]');
    if (status) status.textContent = '';
  }

  function input(node) {
    if (node.hasAttribute('data-report-extra')) {
      includeAddition = node.checked;
      document.getElementById('report-addition').hidden = !includeAddition;
    } else if (node.hasAttribute('data-report-confirm')) {
      approved = node.checked;
    } else if (node.hasAttribute('data-report-korean-confirm')) {
      koreanApproved = node.checked;
    } else if (node.hasAttribute('data-report-korean')) {
      korean[Number(node.dataset.reportKorean)].text = node.value;
      koreanApproved = false;
      clearStatus('data-report-korean-confirm');
    } else if (node.hasAttribute('data-report-field')) {
      const key = node.dataset.reportField;
      if (note) {
        note[Number(key)].text = node.value;
        approved = false;
        clearStatus('data-report-confirm');
      } else if (key === 'addition') addition = node.value;
      else source[key] = node.value;
    }
    const ready = korean ? koreanApproved : approved;
    app.querySelectorAll('[data-action="report-copy"],[data-action="report-download"],[data-action="report-save"]').forEach(b => b.disabled = !ready);
    app.querySelectorAll('[data-action="report-translate"]').forEach(b => b.disabled = !approved);
  }

  function savedText() {
    const title = saved.translated && saved.mode === 'ai' ? `${KOREAN_EXPORT.title}\n${KOREAN_EXPORT.translated}` : KOREAN_EXPORT.title;
    return title + '\n\n' + saved.sections.map(item => item.heading + '\n' + item.text).join('\n\n');
  }

  // 내보내는 노트는 한국어 제목을 쓴다. 한국어본이 있으면 그 글을, 한국어 초안이면 초안을 그대로 쓴다.
  function exportText() {
    const items = (korean || note).filter(item => item.text.trim());
    if (!items.length) throw new Error(t('report.emptyExport'));
    const title = korean && koreanMode === 'ai' ? `${KOREAN_EXPORT.title}\n${KOREAN_EXPORT.translated}` : KOREAN_EXPORT.title;
    return title + '\n\n' + items.map(item => heading(item.key, 'ko') + '\n' + item.text.trim()).join('\n\n');
  }

  async function act(action, session) {
    if (action === 'report-generate') {
      const data = await api('/sessions/' + encodeURIComponent(session.sessionId) + '/counselor-report', {
        confirmed:true, approved_summary:source,
        approved_additions:includeAddition ? [{heading:t('report.additionHeading'), text:addition}] : []
      });
      const sections = {...data, experience:[...data.thoughts, ...data.emotions, ...data.behaviors]};
      note = sectionKeys.map(key => ({key, text:key === 'focus' ? sections.focus || '' : sections[key].join('\n')}));
      note.push(...data.additions.map((item, i) => ({key:`addition_${i}`, text:item.text})));
      draftLanguage = i18n.lang(); approved = false; korean = null; notice = '';
      return;
    }
    if (action === 'report-translate') {
      if (!approved || !note) return;
      const filled = note.filter(item => item.text.trim());
      if (!filled.length) throw new Error(t('report.emptyExport'));
      const data = await api('/sessions/' + encodeURIComponent(session.sessionId) + '/counselor-report/korean', {
        confirmed:true, sections:filled.map(({key, text}) => ({key, text}))
      });
      const translated = Object.fromEntries(data.sections.map(item => [item.key, item.text]));
      korean = filled.map(item => ({key:item.key, text:translated[item.key] ?? '', original:item.text}));
      koreanMode = data.mode; koreanApproved = false; notice = '';
      return;
    }
    if (action === 'report-edit-draft') {
      korean = null; koreanApproved = false; approved = false; notice = '';
      return;
    }
    if (action === 'report-save') {
      if (!note || !(korean ? koreanApproved : approved && !needsKorean())) return;
      const items = (korean || note).filter(item => item.text.trim());
      if (!items.length) throw new Error(t('report.emptyExport'));
      saved = await api('/sessions/' + encodeURIComponent(session.sessionId) + '/counseling-report', {
        confirmed:true, language:draftLanguage, translated:Boolean(korean), ...(korean ? {mode:koreanMode} : {}),
        sections:items.map(item => ({key:item.key, text:item.text, ...(item.original ? {original:item.original} : {})}))
      }, 'PUT');
      view = true; notice = t('report.savedNotice');
      return;
    }
    if (action === 'report-edit') {  // 저장본을 고쳐 새 버전으로 저장한다
      view = false; notice = ''; approved = false; koreanApproved = false; draftLanguage = saved.language;
      note = saved.sections.map(item => ({key:item.key, text:saved.language === 'ko' ? item.text : item.original || ''}));
      korean = saved.language === 'ko' ? null : saved.sections.map(item => ({key:item.key, text:item.text, original:item.original || ''}));
      koreanMode = saved.mode;
      return;
    }
    if (action === 'report-restart') {
      view = false; note = null; korean = null; approved = false; koreanApproved = false; notice = '';
      return;
    }
    let text;
    if (view && saved) text = savedText();
    else {
      if (!note || !(korean ? koreanApproved : approved && !needsKorean())) return;
      text = exportText();
    }
    if (action === 'report-copy') {
      try { await navigator.clipboard.writeText(text); }
      catch { throw new Error(t('report.copyFailed')); }
      notice = t('report.copied');
    } else if (action === 'report-download') {
      const url = URL.createObjectURL(new Blob([text], {type:'text/plain;charset=utf-8'}));
      const link = document.createElement('a');
      link.href = url; link.download = KOREAN_EXPORT.fileName; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      notice = t('report.downloaded');
    }
  }
  return {open, content, input, act};
})();
