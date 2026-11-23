'use strict';

// Export drafts live only in the open page. The source conversation stays intact.
const reportEditor = (() => {
  const sourceLabels = {event:'무슨 일이 있었나', feelings:'내가 느낀 점', unknowns:'아직 모르는 점', wishes:'내가 바라는 것'};
  const headings = {
    focus:'상담에서 이야기하고 싶은 점', events:'무슨 일이 있었나', experience:'그때의 내 생각·감정·행동',
    unknowns:'아직 모르는 점', desired_support:'상담에서 받고 싶은 도움',
  };
  let source, addition, includeAddition, note, approved, notice;

  function open(session) {
    source = Object.fromEntries(Object.keys(sourceLabels).map(key => [key, session.summary?.[key] || '']));
    addition = ''; includeAddition = false; note = null; approved = false; notice = '';
  }

  function field(key, label, value) {
    return `<label class="field">${escape(label)}<textarea rows="2" data-report-field="${escape(key)}">${escape(value)}</textarea></label>`;
  }

  function content() {
    if (!note) return `<div class="intro"><h2>상담에서 나눌 이야기</h2>
      <p>확인한 상황 요약에서 포함할 내용만 남겨 주세요. 실명과 회사명은 관계명으로 바꾸고 연락처와 장소는 지워 주세요.</p></div>
      ${Object.entries(sourceLabels).map(([k, label]) => field(k,label,source[k])).join('')}
      <label class="report-check"><input type="checkbox" data-report-extra ${includeAddition ? 'checked' : ''}>직접 덧붙일 내용 포함</label>
      <div id="report-addition" ${includeAddition ? '' : 'hidden'}>${field('addition','직접 덧붙일 말',addition)}</div>
      <p class="hint">${config.aiMode === 'ai' ? '선택한 내용만 AI에 보내 초안을 만들어요.' : '확인한 내용으로 초안을 만들어요.'}</p>
      ${button('report-generate','이 내용으로 초안 만들기','primary')}`;
    return `<div class="intro"><h2>상담 전 준비 노트</h2><p>상담사에게 보여줄 문장을 직접 고쳐 주세요. 비워 둔 항목은 내보낼 때 빠져요.</p></div>
      ${note.map((item, i) => field(String(i),item.heading,item.text)).join('')}
      <label class="report-check"><input type="checkbox" data-report-confirm ${approved ? 'checked' : ''}>내보낼 내용을 확인했어요</label>
      <div class="actions"><div class="action-row">${button('report-copy','복사하기','secondary',approved ? '' : 'disabled')}
        ${button('report-download','텍스트 내려받기','primary',approved ? '' : 'disabled')}</div>
        ${go('home','홈 화면 가기','text')}</div><p class="hint" role="status">${escape(notice)}</p>`;
  }

  function input(node) {
    if (node.hasAttribute('data-report-extra')) {
      includeAddition = node.checked;
      document.getElementById('report-addition').hidden = !includeAddition;
    } else if (node.hasAttribute('data-report-confirm')) {
      approved = node.checked;
    } else if (node.hasAttribute('data-report-field')) {
      const key = node.dataset.reportField;
      if (note) {
        note[Number(key)].text = node.value;
        approved = false; notice = '';
        app.querySelector('[data-report-confirm]').checked = false;
        app.querySelector('.screen p[role="status"]').textContent = '';
      } else if (key === 'addition') addition = node.value;
      else source[key] = node.value;
    }
    app.querySelectorAll('[data-action="report-copy"],[data-action="report-download"]').forEach(b => b.disabled = !approved);
  }

  async function act(action, session) {
    if (action === 'report-generate') {
      const data = await api('/sessions/' + encodeURIComponent(session.sessionId) + '/counselor-report', {
        confirmed:true, approved_summary:source,
        approved_additions:includeAddition ? [{heading:'직접 덧붙일 말',text:addition}] : []
      });
      const sections = {...data, experience:[...data.thoughts, ...data.emotions, ...data.behaviors]};
      note = Object.entries(headings).map(([key,heading]) => ({heading,
        text:key === 'focus' ? sections.focus || '' : sections[key].join('\n')}));
      note.push(...data.additions);
      approved = false;
      return;
    }
    if (!approved || !note) return;
    const filled = note.filter(item => item.text.trim());
    if (!filled.length) throw new Error('내보낼 내용을 하나 이상 적어 주세요.');
    const text = '상담 전 준비 노트\n\n' + filled.map(item => item.heading + '\n' + item.text.trim()).join('\n\n');
    if (action === 'report-copy') {
      try { await navigator.clipboard.writeText(text); }
      catch { throw new Error('복사 권한을 확인하거나 텍스트 내려받기를 이용해 주세요.'); }
      notice = '준비 노트를 복사했어요.';
    } else if (action === 'report-download') {
      const url = URL.createObjectURL(new Blob([text], {type:'text/plain;charset=utf-8'}));
      const link = document.createElement('a');
      link.href = url; link.download = '다온-상담-준비-노트.txt'; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      notice = '준비 노트를 파일로 내보냈어요.';
    }
  }
  return {open, content, input, act};
})();
