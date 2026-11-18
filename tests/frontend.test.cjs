const {withBrowser,signup,idle}=require('./browser-helper.cjs');
withBrowser(async({page,context,base,click,title,snapshot,assert})=>{
  await snapshot('01-login');await signup(page,click);await title('나의 대화');
  const sessions=async()=> (await (await context.request.get(base+'/api/v1/sessions')).json()).data;
  assert.equal((await sessions()).length,0);
  await click('+ 새 대화');assert.equal(await page.getByRole('button',{name:'이야기 시작하기',exact:true}).isDisabled(),true);
  await page.locator('#concern').fill('  ');assert.equal(await page.getByRole('button',{name:'이야기 시작하기',exact:true}).isDisabled(),true);
  await snapshot('02-concern-empty');await click('뒤로 가기');assert.equal((await sessions()).length,0);
  await click('+ 새 대화');await page.locator('#concern').fill('친구가 약속을 취소해서 서운해요.');await click('이야기 시작하기');await title('상황 정리');
  await page.setViewportSize({width:360,height:620});
  await page.waitForFunction(()=>document.querySelector('.clarification-dock').getBoundingClientRect().bottom === innerHeight);
  const summarize = page.getByRole('button',{name:'정리하기',exact:true});
  assert.equal(await page.locator('#answer').evaluate(input=>getComputedStyle(input).resize),'none');
  const footerPositions = () => page.evaluate(() => ['#answer','[data-action="summarize"]']
    .map(selector=>document.querySelector(selector).getBoundingClientRect().top));
  const initialFooter = await footerPositions();
  for(const answer of ['당일에 취소했어요','서운하고 화가 났어요','미리 말해주면 좋겠어요']){
    assert.equal(await summarize.isDisabled(),true);
    await page.locator('#answer').fill(answer);await click('답변 보내기');
    assert.deepEqual(await footerPositions(),initialFooter);
  }
  assert.equal(await summarize.isEnabled(),true);
  const conversation = page.locator('.clarification-log');
  assert.equal(await conversation.evaluate(log=>log.scrollTop>0 && log.scrollHeight-log.clientHeight-log.scrollTop<2),true);
  await conversation.evaluate(log=>{log.scrollTop=0;});
  assert.deepEqual(await footerPositions(),initialFooter);
  assert.equal(await page.evaluate(()=>window.scrollY),0);
  await page.setViewportSize({width:360,height:455});
  await page.waitForFunction(()=>document.querySelector('#answer').getBoundingClientRect().bottom <= innerHeight);
  await page.setViewportSize({width:410,height:850});
  await snapshot('03-clarification');await click('정리하기');await title('상황 요약');
  let saveAttempts=0;
  await page.route('**/state',async route=>{saveAttempts++;if(saveAttempts===1)await route.fulfill({status:500,contentType:'application/json',body:JSON.stringify({error:{code:'STORAGE_FAILED',message:'검증용 저장 실패'}})});else await route.continue();});
  await page.locator('#summary-event').fill('저장 실패에도 유지할 입력');await page.waitForFunction(()=>document.querySelector('#error')?.textContent.includes('저장 실패'));
  assert.equal(await page.locator('#summary-event').inputValue(),'저장 실패에도 유지할 입력');
  await page.locator('#summary-event').fill('직접 수정한 사건');await page.waitForTimeout(1000);assert.equal(saveAttempts,1,'A failed save is not retried automatically');
  await click('저장 다시 시도');assert.equal(saveAttempts,2);await page.unroute('**/state');await click('수정 내용 저장하기');
  await click('조금 더 이야기하기');await page.reload();await title('상황 정리');await click('저장한 요약 보기');
  assert.equal(await page.locator('#summary-event').inputValue(),'직접 수정한 사건');await snapshot('04-summary');
  await click('더보기 메뉴');assert.equal(await page.locator('#menu').isVisible(),true);await page.keyboard.press('Escape');assert.equal(await page.locator('#menu').count(),0);
  await click('AI와 대화 연습하기');await title('대화 연습');await click('마치기');await title('대화 돌아보기');
  assert.match(await page.locator('.transcript').innerText(),/아직 대화 기록/);await click('피드백 보기');assert.match(await page.locator('#error').innerText(),/대화 기록이 없어/);
  await click('뒤로 가기');await title('대화 연습');
  // Lose a response after the server saved it, then explicitly submit again.
  let dropped=false;
  await page.route('**/practice/messages',async route=>{if(!dropped){dropped=true;await route.fetch();await route.abort('failed');}else await route.continue();});
  await page.locator('#message').fill('내 마음을 이해해 줬으면 좋겠어.');await click('말 건네기');
  assert.match(await page.locator('#error').innerText(),/서버에 연결/);await click('말 건네기');await page.unroute('**/practice/messages');
  assert.equal((await sessions())[0].practice.messages.filter(m=>m.role==='user').length,1);
  await page.locator('.practice-stage .coach-sprite.is-speaking').waitFor();
  await page.setViewportSize({ width: 320, height: 640 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
  await page.setViewportSize({ width: 410, height: 850 });
  await snapshot('05-practice');
  let releaseReply;
  const replyGate = new Promise(resolve => { releaseReply = resolve; });
  await page.route('**/practice/messages', async route => {
    await replyGate;
    await route.continue();
  });
  await page.locator('#message').fill('<img src=x onerror=alert(1)>');
  try {
    await page.getByRole('button', { name: '말 건네기' }).click();
    await page.locator('.practice-typing').waitFor();
    assert.equal(await page.locator('.busy-overlay').count(), 0);
    assert.equal(await page.locator('.practice-line').isVisible(), false);
  } finally {
    releaseReply();
  }
  await idle(page);
  await page.unroute('**/practice/messages');
  await page.locator('.practice-stage .coach-sprite.is-speaking').waitFor();
  assert.equal(await page.locator('.practice-stage .coach-sprite').count(), 1);
  assert.equal(await page.locator('.practice-line img').count(), 0);
  assert.match(await page.locator('.practice-line').innerText(), /img src=x/);
  assert.equal(await page.locator('.practice-log').isVisible(), false);
  await page.locator('.practice-history summary').click();
  assert.equal(await page.locator('.practice-log li:visible').count(), 4);
  await page.locator('.practice-history summary').click();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 410);
  await click('마치기');await page.locator('#thought').fill('다른 사정이 있었을 수도 있겠네요.');await click('대화 전체 돌아보기');await title('대화 전체 기록');
  assert.match(await page.locator('.transcript').innerText(),/내 마음을 이해/);await click('돌아보기로');assert.equal(await page.locator('#thought').inputValue(),'다른 사정이 있었을 수도 있겠네요.');await snapshot('06-reflection');
  await page.route('**/feedback/generations', async route => {
    const response = await route.fetch();
    const payload = await response.json();
    payload.data.feedback.response = '연습 상대의 대답을 살펴봤어요.\n'.repeat(36) + '피드백 마지막 문장';
    await route.fulfill({response,json:payload});
  });
  await click('피드백 보기');await title('대화 피드백');await page.unroute('**/feedback/generations');
  await snapshot('07-feedback');
  await page.setViewportSize({width:320,height:455});
  const feedbackContent = page.getByRole('region',{name:'다온 코치의 피드백'});
  const feedbackButtons = () => page.locator('.feedback-dock button').evaluateAll(buttons =>
    buttons.map(button => button.getBoundingClientRect().top));
  const initialFeedbackButtons = await feedbackButtons();
  await page.waitForFunction(() => document.querySelector('.feedback-dock').getBoundingClientRect().bottom === innerHeight);
  await click('상대 반응');
  assert.match(await feedbackContent.locator('.coach-message p').innerText(), /피드백 마지막 문장$/);
  assert.deepEqual(await feedbackButtons(),initialFeedbackButtons);
  assert.equal(await feedbackContent.evaluate(content => {
    content.scrollTop = content.scrollHeight;
    return content.scrollTop > 0 && content.scrollHeight - content.clientHeight - content.scrollTop < 2;
  }),true);
  assert.equal(await page.evaluate(() => window.scrollY),0);
  assert.deepEqual(await feedbackButtons(),initialFeedbackButtons);
  await click('다른 관점');
  assert.equal(await page.getByRole('button',{name:'다른 관점',pressed:true}).isVisible(),true);
  assert.deepEqual(await feedbackButtons(),initialFeedbackButtons);
  await click('돌아보기 마치기');await title('나의 대화');
  assert.equal((await sessions())[0].status,'completed');await snapshot('08-home-completed');await click('대화와 피드백 보기');await title('대화 피드백');assert.equal((await sessions())[0].status,'completed');
  await page.setViewportSize({width:360,height:780});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth),false);await snapshot('09-mobile');
  await page.route('**/api/v1/sessions', async route => {
    const response = await route.fetch();
    const payload = await response.json();
    const completed = payload.data[0];
    payload.data = Array.from({length: 12}, (_, index) => ({...completed,sessionId: `fixture-${index}`}));
    await route.fulfill({response,json:payload});
  });
  await click('홈 화면 가기');
  const mainTabs = page.getByRole('navigation',{name:'주요 메뉴'});
  const tabBounds = () => mainTabs.boundingBox();
  for (const viewport of [{width:360,height:640}, {width:850,height:650}]) {
    await page.setViewportSize(viewport);
    const start = await tabBounds();
    const desktopInset = viewport.width >= 540 ? 29 : 0;
    assert.equal(start.y + start.height, viewport.height - desktopInset);
    assert.equal(await page.locator('.home-screen').evaluate(content => {
      content.scrollTop = content.scrollHeight;
      return content.scrollTop > 0 && content.scrollHeight - content.clientHeight - content.scrollTop < 2;
    }),true);
    assert.equal(await page.evaluate(() => document.documentElement.scrollHeight),viewport.height);
    assert.deepEqual(await tabBounds(),start);
    await click('마이페이지');await title('마이페이지');
    assert.deepEqual(await tabBounds(),start);
    assert.equal(await mainTabs.getByRole('button',{name:'마이페이지'}).getAttribute('aria-current'),'page');
    await click('나의 대화');await title('나의 대화');
    assert.deepEqual(await tabBounds(),start);
  }
  console.log('PASS: full six-step browser flow, draft restoration, zero turns, lost response deduplication, XSS, completion and mobile layout');
}).catch(error=>{console.error(error);process.exitCode=1;});
