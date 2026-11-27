const fs=require('node:fs');
const {withBrowser,idle}=require('./browser-helper.cjs');
// Korean/English screens (demo model, no external calls): the globe button on the first screen switches the
// language at once, the choice is kept, the whole conversation runs in English, the counselor report is
// exported in Korean, and My Page switches the language back.
const HANGUL=/[가-힣]/;
withBrowser(async({page,click,title,snapshot,assert})=>{
  const appText=()=>page.locator('#app').innerText();
  const noHangul=async where=>{const text=await appText();assert.ok(!HANGUL.test(text),`${where} shows Korean text: ${text.match(/.{0,30}[가-힣]+.{0,30}/)?.[0]}`);};
  const fitsPhone=async where=>{
    await page.setViewportSize({width:320,height:640});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),320,`${where} fits a 320px screen`);
    await page.setViewportSize({width:410,height:850});
  };

  // 1. The first screen: a globe button opens the two languages, written in their own language.
  const globe=page.locator('.header [data-action="language-menu"]');
  assert.equal(await globe.count(),1,'The login screen has the globe language button');
  assert.equal(await globe.locator('svg.globe-icon').count(),1);
  assert.match(await globe.getAttribute('aria-label'),/Language/);
  assert.equal(await globe.getAttribute('aria-expanded'),'false');
  await globe.click();await idle(page);
  const menu=page.locator('#language-menu');
  assert.deepEqual(await menu.getByRole('button').allInnerTexts(),['한국어','English']);
  assert.equal(await menu.getByRole('button',{name:'한국어'}).getAttribute('aria-pressed'),'true');
  await fitsPhone('The open language menu');
  await snapshot('i18n-01-menu');
  await page.locator('#email').fill('kept@example.com');
  await menu.getByRole('button',{name:'English'}).click();await idle(page);

  // 2. One tap changes everything right away, and the choice is kept.
  await title('Log in');
  assert.equal(await page.locator('#language-menu').count(),0,'The menu closes after a choice');
  assert.equal(await page.evaluate(()=>document.documentElement.lang),'en');
  assert.equal(await page.title(),'Daon AI · Conversation practice');
  assert.equal(await page.evaluate(()=>localStorage.getItem('daon.language')),'en');
  assert.equal(await page.locator('#email').inputValue(),'kept@example.com','Typed input survives the switch');
  assert.match(await globe.innerText(),/English/);
  await noHangul('The English login screen');
  await page.reload();await title('Log in');
  await click('New here? Sign up');await title('Sign up');
  assert.equal(await page.locator('.header [data-action="language-menu"]').count(),1,'Sign-up also has the globe button');
  await page.locator('#name').fill('Alex');await page.locator('#email').fill('english@example.com');
  await page.locator('#password').fill('password123');await page.locator('#passwordConfirmation').fill('password123');
  await click('Sign up');await title('My chats');
  assert.equal(await page.locator('.header [data-action="language-menu"]').count(),0,'After login the language lives in My Page');
  await noHangul('Home');

  // 3. The whole conversation in English.
  await click('+ New chat');await title('Understand the situation');
  await page.locator('#concern').fill('My friend canceled our plans on the day and I felt hurt.');
  await click('Start');await title('Understand the situation');
  const answer=async text=>{await page.locator('#answer').fill(text);await click('Send answer');};
  await answer("She texted me an hour before we were supposed to meet and said she couldn't come.");
  await answer('I felt sad and a bit angry, like I was not important to her.');
  await answer('I wish she would tell me earlier next time.');
  assert.match(await page.locator('.clarification-tools').innerText(),/Saved answers: 3/);
  await noHangul('Talking it through');
  await click('Summarize');await title('Situation summary');
  assert.match(await page.locator('.summary-field').first().innerText(),/What happened/);
  await click('Practice with AI');await title('Practice');
  await page.locator('.goal-option').first().click();await idle(page);
  await click('Start practicing this goal');
  assert.match(await page.locator('.practice-meta').innerText(),/Daon · playing my friend · practice[\s\S]*0\/20 turns · Normal/);
  await page.locator('#message').fill('When you canceled on the day, I felt hurt.');await click('Send');
  await page.locator('#message').fill('Could you let me know a day earlier next time?');await click('Send');
  assert.match(await page.locator('.practice-meta').innerText(),/2\/20 turns/);
  assert.equal(await page.locator('.practice-log .assistant .message-label').last().innerText(),'My friend (Daon)');
  await noHangul('Practice');
  await fitsPhone('Practice');
  await snapshot('i18n-02-practice');
  await click('Finish practice');await title('Reflection');
  await page.locator('#thought').fill('I could ask her directly.');
  await click('See feedback');await title('Conversation feedback');
  assert.deepEqual(await page.locator('.coach-topics button').allInnerTexts(),['My words','Their response','Another view','Next time']);
  await noHangul('Feedback');
  await click('Finish reflecting');await title('My chats');
  assert.match(await page.locator('.stage-progress').innerText(),/6\/6 · Conversation feedback/);

  // 4. The counselor gets a Korean note: English draft -> Korean version checked side by side -> export.
  await click('Counselor report');await title('Counselor report');
  assert.match(await appText(),/Counselors read Korean/);
  await page.getByLabel('Add something of my own').check();
  await page.getByLabel('My own note',{exact:true}).fill('I want to practice starting hard conversations. Email me at alex@example.com');
  await click('Make a draft from this');
  const makeKorean=page.getByRole('button',{name:'Make the Korean version for my counselor'});
  assert.equal(await makeKorean.isDisabled(),true);
  assert.equal(await page.getByRole('button',{name:'Download text'}).count(),0,'An English draft is not exported as it is');
  assert.match(await page.getByLabel('My own note').inputValue(),/\[email removed\]/);
  await noHangul('The English draft');
  await page.getByLabel("I've checked the draft").check();
  await makeKorean.click();await idle(page);
  const korean=await appText();
  assert.match(korean,/Korean version for your counselor/);
  assert.match(korean,/Demo mode can't translate/,'Demo mode says it did not translate');
  assert.match(korean,/무슨 일이 있었나/,'Counselor headings are Korean');
  assert.match(korean,/What I wrote/);
  assert.equal(await page.locator('.report-korean textarea').first().getAttribute('lang'),'ko');
  const download=page.getByRole('button',{name:'Download text'});
  assert.equal(await download.isDisabled(),true);
  await page.getByLabel("I've checked the Korean version").check();
  await fitsPhone('The Korean version');
  await snapshot('i18n-03-korean');
  const file=page.waitForEvent('download');
  await download.click();await idle(page);
  const saved=await file;
  assert.equal(saved.suggestedFilename(),'다온-상담-준비-노트.txt');
  const exported=fs.readFileSync(await saved.path(),'utf8');
  assert.match(exported,/^상담 전 준비 노트\n\n무슨 일이 있었나\n/);
  assert.match(exported,/직접 덧붙일 말\nI want to practice starting hard conversations\. Email me at \[이메일 생략\]/);
  assert.ok(!/What happened|My own note/.test(exported),'Export headings are Korean');

  // 5. My Page: the language setting, changed back to Korean in one tap.
  await click('Go to home');await title('My chats');
  await page.getByRole('navigation',{name:'Main menu'}).getByRole('button',{name:'My page'}).click();await idle(page);
  await title('My page');
  const row=page.locator('.settings-list .language-row');
  assert.equal(await row.locator('svg.globe-icon').count(),1);
  assert.match(await row.innerText(),/Language[\s\S]*English/);
  await row.click();await idle(page);await title('Language');
  const options=page.locator('.language-card .language-choice');
  assert.deepEqual(await options.allInnerTexts(),['한국어','English']);
  assert.equal(await options.nth(1).getAttribute('aria-pressed'),'true');
  await fitsPhone('The language screen');
  await options.nth(0).click();await idle(page);
  await title('언어 설정');
  assert.match(await page.locator('.language-updated').innerText(),/언어를 바꿨어요[\s\S]*한국어/);  // 저장 확인 카드
  await click('확인');
  assert.equal(await page.locator('.language-updated').count(),0);
  assert.equal(await page.evaluate(()=>document.documentElement.lang),'ko');
  assert.equal(await page.evaluate(()=>localStorage.getItem('daon.language')),'ko');
  assert.equal(await page.locator('.language-card .language-choice').nth(0).getAttribute('aria-pressed'),'true');
  await click('뒤로 가기');await title('마이페이지');
  assert.match(await page.locator('.settings-list .language-row').innerText(),/언어 설정[\s\S]*한국어/);
  await snapshot('i18n-04-mypage');

  // 6. Server-made labels follow the switch too: the saved practice shows Korean labels after switching.
  await page.getByRole('navigation',{name:'주요 메뉴'}).getByRole('button',{name:'나의 대화'}).click();await idle(page);
  await click('대화와 피드백 보기');await title('대화 피드백');
  assert.deepEqual(await page.locator('.coach-topics button').allInnerTexts(),['내 표현','상대 반응','다른 관점','다음 대화']);
  console.log('PASS: Korean/English — globe button on the first screen, instant switch kept on reload, English conversation, Korean counselor export, My Page language setting');
}).catch(error=>{console.error(error);process.exitCode=1;});
