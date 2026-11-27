const fs=require('node:fs');
const path=require('node:path');
const {spawnSync}=require('node:child_process');
const {withBrowser,signup,idle}=require('./browser-helper.cjs');
// Professor feedback patch (Figma '교수님 피드백' mockups, demo model): three bottom tabs, practice kept across
// screens, '리포트 작성 완료', applying from a chat card and from the tab with the Korean preview and the confirm
// dialog, the submitted state on the home card, the language saved to the account (with a failed save that keeps
// the current language), and the counselor screens of the center.
withBrowser(async({page,click,title,snapshot,assert,db})=>{
  const root=path.resolve(__dirname,'..');
  const fitsPhone=async where=>{
    await page.setViewportSize({width:320,height:640});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),320,`${where} fits a 320px screen`);
    await page.setViewportSize({width:410,height:850});
  };
  const cardOf=text=>page.locator('.session-card').filter({hasText:text});
  await signup(page,click,'counseling@example.com');await title('나의 대화');

  // 1. Bottom menu: 나의 대화 · 상담 신청 · 마이페이지 with the mockup icons.
  const tabs=page.getByRole('navigation',{name:'주요 메뉴'});
  assert.deepEqual(await tabs.getByRole('button').allInnerTexts(),['나의 대화','상담 신청','마이페이지']);
  assert.deepEqual(await tabs.locator('img.tab-icon').evaluateAll(icons=>icons.map(icon=>icon.getAttribute('src'))),
    ['/icons/tab-chat.svg','/icons/tab-counseling.svg','/icons/tab-person.svg']);

  // 2. A conversation up to practice. Leaving the practice for My Page and coming back keeps the role,
  //    difficulty, history and progress, and the next message still goes to the same partner (기능명세 5.1).
  await click('+ 새 대화');await page.locator('#concern').fill('팀 회의에서 말하기가 어려웠어요.');await click('이야기 시작하기');await title('상황 정리');
  const answer=async text=>{await page.locator('#answer').fill(text);await click('답변 보내기');};
  await answer('회의 한 시간 전에 일정이 바뀌었다는 메시지를 받았어요.');
  await answer('당황했고 서운했어요.');
  await answer('다음에는 미리 알려 주면 좋겠어요.');
  await click('정리하기');await title('상황 요약');
  await click('AI와 대화 연습하기');await title('대화 연습');
  await page.locator('.goal-option').first().click();await idle(page);
  await click('어려움');
  await click('이 목표로 연습 시작하기');
  await page.locator('#message').fill('회의 일정이 갑자기 바뀌어서 저는 당황했어요.');await click('보내기');
  const meta=await page.locator('.practice-meta').innerText();
  const before=await page.locator('.practice-log .message-row').count();
  assert.match(meta,/1\/20회 · 어려움/);
  await page.getByRole('button',{name:'더보기 메뉴'}).click();await idle(page);
  await click('마이페이지 설정');await title('마이페이지');
  await click('뒤로 가기');await title('대화 연습');
  assert.equal(await page.locator('.practice-meta').innerText(),meta);
  assert.equal(await page.locator('.practice-log .message-row').count(),before);
  await page.locator('#message').fill('다음에는 하루 전에 알려 주실 수 있을까요?');await click('보내기');
  assert.match(await page.locator('.practice-meta').innerText(),/2\/20회 · 어려움/);
  const role=await page.locator('.practice-log .assistant .message-label').last().innerText();
  assert.match(role,/\(다온\)$/);
  await click('연습 마치기');await page.locator('#thought').fill('미리 말해 달라고 할 수 있었어요.');
  await click('피드백 보기');await title('대화 피드백');
  await click('상담 전 리포트 작성');await title('상담 전 리포트');
  await click('뒤로 가기');await title('나의 대화');
  const card=cardOf('팀 회의에서 말하기');
  assert.equal(await card.getByRole('button',{name:'상담 신청하기'}).count(),0,'No report yet: no apply button');

  // 3. '리포트 작성 완료' saves the checked Korean report and the card becomes ready to apply.
  await card.getByRole('button',{name:'상담 전 리포트'}).click();await idle(page);await title('상담 전 리포트');
  await click('이 내용으로 초안 만들기');
  const save=page.getByRole('button',{name:'리포트 작성 완료'});
  assert.equal(await save.isDisabled(),true);
  await page.getByLabel('무슨 일이 있었나').fill('회의 일정이 갑자기 바뀌어 준비 시간이 부족했어요.');
  await page.getByLabel('내보낼 내용을 확인했어요').check();
  await save.click();await idle(page);
  assert.match(await page.locator('.screen').innerText(),/저장한 상담 전 리포트[\s\S]*버전 1[\s\S]*회의 일정이 갑자기 바뀌어 준비 시간이 부족했어요/);
  await click('홈 화면 가기');await title('나의 대화');
  assert.match(await card.locator('.card-status').innerText(),/상담 전 리포트 작성 완료/);
  await click('+ 새 대화');await page.locator('#concern').fill('진행 중인 다른 고민');await click('이야기 시작하기');await title('상황 정리');
  await click('뒤로 가기');await title('나의 대화');
  assert.equal(await cardOf('진행 중인 다른 고민').getByRole('button',{name:'상담 신청하기'}).count(),0,'In progress: no apply button');
  await snapshot('counsel-01-home-ready');

  // 4. From the card: centers → center → that report already selected, Korean preview, preferred language.
  await card.getByRole('button',{name:'상담 신청하기'}).click();await idle(page);await title('상담 신청');
  assert.match(await page.locator('.selected-chat').innerText(),/선택한 대화 · 팀 회의에서 말하기/);
  const centers=page.locator('.center-card');
  assert.equal(await centers.count(),2);
  assert.match(await centers.first().innerText(),/다온 마음상담센터[\s\S]*예시[\s\S]*서울 · 대면 및 온라인 상담[\s\S]*한국어[\s\S]*영어/);
  await fitsPhone('The center list');
  await snapshot('counsel-02-centers');
  await centers.first().getByRole('button',{name:'센터 보기'}).click();await idle(page);await title('상담센터');
  assert.match(await page.locator('.screen').innerText(),/센터 소개[\s\S]*상담 안내/);
  await click('상담 신청하기');await title('상담 신청');
  const chosen=page.locator('.apply-option[aria-pressed="true"]');
  assert.match(await chosen.innerText(),/팀 회의에서 말하기[\s\S]*완료한 대화 · \d{4}\.\d{2}\.\d{2}/);
  assert.match(await page.locator('.report-sheet').innerText(),/상담 전 준비 노트[\s\S]*무슨 일이 있었나[\s\S]*준비 시간이 부족했어요/);
  await click('영어');
  assert.equal(await page.getByRole('button',{name:'영어',exact:true}).getAttribute('aria-pressed'),'true');
  await fitsPhone('The report selection');
  await snapshot('counsel-03-apply');

  // 5. The confirm dialog: '돌아가기' keeps the choice; '제출하기' saves the application once.
  const dialog=page.getByRole('dialog',{name:'상담 신청을 제출할까요?'});
  await click('리포트 확인하고 제출하기');
  assert.match(await dialog.innerText(),/다온 마음상담센터에 선택한 한국어 리포트를 전달합니다/);
  await dialog.getByRole('button',{name:'돌아가기'}).click();
  assert.equal(await dialog.isVisible(),false);
  assert.equal(await page.locator('.apply-option[aria-pressed="true"]').count(),1);
  await click('리포트 확인하고 제출하기');
  await dialog.getByRole('button',{name:'제출하기'}).click();
  await page.getByRole('heading',{name:'상담 신청을 보냈어요'}).waitFor();
  await snapshot('counsel-04-applied');
  await click('나의 대화로');await title('나의 대화');
  assert.match(await card.locator('.card-status').innerText(),/상담 신청 완료 · 다온 마음상담센터\s*신청일 \d{4}\.\d{2}\.\d{2}/);
  assert.equal(await card.getByRole('button',{name:'상담 신청하기'}).count(),0,'Submitted: no apply button');
  assert.equal(await card.getByRole('button',{name:'상담 전 리포트 보기'}).count(),1);

  // 6. From the tab nothing is preselected, and a submitted chat is not offered again.
  await tabs.getByRole('button',{name:'상담 신청'}).click();await idle(page);await title('상담 신청');
  assert.equal(await page.locator('.selected-chat').count(),0);
  await page.locator('.center-card').nth(1).getByRole('button',{name:'센터 보기'}).click();await idle(page);
  await click('상담 신청하기');
  assert.match(await page.locator('.empty').innerText(),/제출할 수 있는 리포트가 없어요/);

  // 7. Language: saving to the account fails once (the screen stays Korean, the choice waits for a retry), then works.
  await click('나의 대화로');await title('나의 대화');
  await tabs.getByRole('button',{name:'마이페이지'}).click();await idle(page);await title('마이페이지');
  await page.locator('.settings-list .language-row').click();await idle(page);await title('언어 설정');
  await page.route('**/api/v1/me/preferences/language',route=>route.fulfill({status:500,contentType:'application/json',
    body:JSON.stringify({error:{code:'SERVER_ERROR',message:'저장 여부를 확인하지 못했어요. 입력을 유지하고 기록을 다시 열어 주세요.'}})}),{times:1});
  await page.locator('.language-choice',{hasText:'English'}).click();await idle(page);
  await title('언어 설정');
  assert.equal(await page.evaluate(()=>document.documentElement.lang),'ko');
  assert.equal(await page.locator('.language-choice',{hasText:'English'}).getAttribute('aria-pressed'),'true');
  assert.match(await page.locator('.language-failed').innerText(),/언어를 저장하지 못해/);
  await click('다시 저장하기');await title('Language');
  assert.match(await page.locator('.language-updated').innerText(),/Language updated[\s\S]*Your app language is now English\./);
  await click('OK');
  await page.getByRole('button',{name:'Back'}).click();await idle(page);await title('My page');
  await click('Log out');await title('Log out');await page.locator('.screen').getByRole('button',{name:'Log out'}).click();await idle(page);
  await title('Log in');
  await page.evaluate(()=>localStorage.setItem('daon.language','ko'));  // 다른 기기처럼: 화면은 한국어로 시작
  await page.reload();await title('로그인');
  await page.locator('#email').fill('counseling@example.com');await page.locator('#password').fill('password123');
  await click('로그인');await title('My chats');  // 다시 로그인하면 계정에 저장된 영어
  assert.match(await cardOf('팀 회의에서 말하기').locator('.card-status').innerText(),/Application submitted · Daon Counseling Center\s*Submitted [A-Z][a-z]{2} \d{1,2}, \d{4}/);
  await page.getByRole('navigation',{name:'Main menu'}).getByRole('button',{name:'My page'}).click();await idle(page);
  await click('Log out');await page.locator('.screen').getByRole('button',{name:'Log out'}).click();await idle(page);await title('Log in');

  // 8. The counselor of the center: login, new application with the preferred language, the Korean report as
  //    submitted, mark as reviewed (kept once), filters.
  const issued=spawnSync(process.env.PYTHON||'python',['-m','backend.web.counselors','add','--center','daon-mind',
    '--email','counselor@example.com','--name','김상담','--password-stdin'],
    {cwd:root,input:'password123\n',encoding:'utf8',env:{...process.env,DAON_DB:db,DAON_DATABASE_URL:'',SUPABASE_URL:'',
      SUPABASE_PUBLISHABLE_KEY:'',DAON_STORAGE:'',VERCEL:'',OPENAI_API_KEY:''}});
  assert.equal(issued.status,0,issued.stderr);
  await click('Are you a counselor? Counselor login');await title('Counselor login');
  await page.locator('#email').fill('counseling@example.com');await page.locator('#password').fill('password123');
  await page.locator('.screen').getByRole('button',{name:'Log in'}).click();await idle(page);
  assert.match(await page.locator('#error').innerText(),/not registered as a counselor/);
  await page.locator('#email').fill('counselor@example.com');await page.locator('#password').fill('password123');
  await page.locator('.screen').getByRole('button',{name:'Log in'}).click();await idle(page);await title('Applications');
  const application=page.locator('.application-card');
  assert.equal(await application.count(),1);
  assert.match(await application.innerText(),/목업 검증[\s\S]*New[\s\S]*Preferred language · English[\s\S]*Submitted · /);
  await fitsPhone('The application list');
  await snapshot('counsel-05-admin-list');
  await click('View application');await title('Application details');
  assert.match(await page.locator('.report-sheet').innerText(),/상담 전 준비 노트[\s\S]*준비 시간이 부족했어요/);
  assert.match(await page.locator('.screen').innerText(),/Report as submitted · version 1/);
  await click('Mark as reviewed');
  assert.match(await page.locator('.application-card').innerText(),/Reviewed[\s\S]*Reviewed · [\s\S]*김상담/);
  assert.equal(await page.getByRole('button',{name:'Mark as reviewed'}).count(),0);
  await snapshot('counsel-06-admin-detail');
  await click('Back to list');await title('Applications');
  await click('New');assert.match(await page.locator('.empty').innerText(),/No applications match/);
  await click('Reviewed');assert.equal(await page.locator('.application-card').count(),1);
  await page.reload();await title('Applications');  // 상담사 세션으로 다시 연다
  await click('Log out');await title('Counselor login');
  console.log('PASS: counseling — three tabs, practice kept across screens, report saved, apply from card and tab with the confirm dialog, submitted state, language saved to the account with failure recovery, counselor login, list, Korean report as submitted, review and filters');
}).catch(error=>{console.error(error);process.exitCode=1;});
