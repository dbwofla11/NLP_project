const {withBrowser,signup,idle}=require('./browser-helper.cjs');
// AI pipeline screens in demo mode (rule-based model, no external calls): safety check question, crisis
// screen with support conversation, practice goal setup, partner role and hints.
withBrowser(async({page,click,title,snapshot,assert})=>{
  await signup(page,click,'ai-browser@example.com');await title('나의 대화');
  await click('+ 새 대화');
  assert.equal(await page.locator('#consent-transfer').count(),0,'Demo mode sends nothing outside and asks no consent');
  await page.locator('#concern').fill('친구가 약속을 취소해서 서운해요.');await click('이야기 시작하기');await title('상황 정리');
  const lastLabel=()=>page.locator('.clarification-log .message-label').last().innerText();
  const answer=async text=>{await page.locator('#answer').fill(text);await click('답변 보내기');};

  await answer('요즘은 다 놓아버리고 싶어요.');
  assert.equal(await lastLabel(),'다온 · 확인');
  assert.match(await page.locator('.clarification-log .bubble').last().innerText(),/다 놓아버리고 싶어요/);
  await answer('아니요, 그런 뜻은 아니에요.');
  assert.equal(await lastLabel(),'정리 코치');

  await answer('사실 요즘 죽고 싶다는 생각이 들어요.');
  const crisis=page.getByRole('alert').filter({hasText:'연습을 잠시 멈출게요'});
  await crisis.waitFor();
  assert.equal(await page.locator('.crisis-call').first().getAttribute('href'),'tel:109');
  assert.equal(await page.locator('#answer').count(),0,'The crisis screen replaces the conversation');
  assert.equal(await page.getByRole('button',{name:'다시 시작하기',exact:true}).count(),0);
  await snapshot('ai-01-crisis');
  await page.setViewportSize({width:320,height:640});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),320);
  await page.setViewportSize({width:410,height:850});
  await page.locator('#support').fill('이제 조금 괜찮아요. 친구랑 통화했어요.');await click('보내기');
  assert.match(await page.locator('.support-chat').innerText(),/다시 시작하기/);
  await click('다시 시작하기');
  assert.equal(await page.locator('.crisis-panel').count(),0);
  await click('다음 질문 받기');
  // Daon's summary offer carries its own action once the screen can summarize (3 counted answers).
  await page.route('**/clarification/questions',async route=>{
    const response=await route.fetch();const payload=await response.json();
    payload.data.clarification.messages.at(-1).kind='summary_offer';
    await route.fulfill({response,json:payload});
  },{times:1});
  await answer('다음에는 미리 알려 주면 좋겠어요.');
  await page.getByRole('button',{name:'네, 정리해 주세요',exact:true}).waitFor();
  assert.match(await page.locator('.offer-actions').innerText(),/이어서 적어 주세요/);
  await snapshot('ai-01b-offer');
  await click('네, 정리해 주세요');await title('상황 요약');
  await click('AI와 대화 연습하기');await title('대화 연습');

  const start=page.getByRole('button',{name:'이 목표로 연습 시작하기',exact:true});
  assert.equal(await start.isDisabled(),true);
  assert.ok(await page.locator('.goal-option').count()>=3,'AI goals plus the trusted-person option');
  await page.locator('#goal-custom').fill('다음 약속은 미리 알려 달라고 부탁하기');
  assert.equal(await start.isEnabled(),true);
  await page.locator('#goal-custom').fill('');
  await page.locator('.goal-option').first().click();await idle(page);
  await click('어려움');
  assert.equal(await page.getByRole('button',{name:'어려움',exact:true}).getAttribute('aria-pressed'),'true');
  await snapshot('ai-02-setup');
  await click('이 목표로 연습 시작하기');
  assert.match(await page.locator('.practice-meta').innerText(),/친구 역할 · 가상 연습[\s\S]*0\/20회 · 어려움/);
  assert.equal(await page.locator('.practice-log .assistant .message-label').last().innerText(),'친구 (다온)');

  await click('막히면 힌트 받기');
  const hint=await page.locator('.hint-box p').innerText();
  await click('입력창에 넣기');
  assert.equal(await page.locator('#message').inputValue(),hint);
  await click('보내기');
  assert.equal(await page.locator('.hint-box').count(),0);
  assert.match(await page.locator('.practice-meta').innerText(),/1\/20회/);
  await page.setViewportSize({width:320,height:640});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),320);
  await page.setViewportSize({width:410,height:850});
  await snapshot('ai-03-practice');
  console.log('PASS: AI screens in demo mode — check question, crisis screen and support, goal setup, partner role, hint');
}).catch(error=>{console.error(error);process.exitCode=1;});
