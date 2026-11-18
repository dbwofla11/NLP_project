const {withBrowser,signup}=require('./browser-helper.cjs');
withBrowser(async({page,context,browser,base,click,title,assert})=>{
  await signup(page,click);await click('마이페이지');await click('계정 정보 수정');await page.locator('#name').fill('변경한 이름');await page.locator('#email').fill('updated@example.com');await click('수정 내용 저장하기');await title('마이페이지');
  assert.match(await page.locator('.card').innerText(),/변경한 이름/);
  await click('비밀번호 변경');await page.locator('#currentPassword').fill('wrong-pass');await page.locator('#newPassword').fill('new-password123');await page.locator('#passwordConfirmation').fill('new-password123');await click('비밀번호 변경하기');
  assert.match(await page.locator('#error').innerText(),/현재 비밀번호/);assert.equal(await page.locator('#newPassword').inputValue(),'new-password123');await page.locator('#currentPassword').fill('password123');await click('비밀번호 변경하기');
  await click('로그아웃');await click('취소');await title('마이페이지');await click('로그아웃');await click('로그아웃');await title('로그인');
  await page.locator('#email').fill('updated@example.com');await page.locator('#password').fill('new-password123');await click('로그인');await title('나의 대화');
  const other=await browser.newContext();assert.equal((await other.request.get(base+'/api/v1/sessions')).status(),401);await other.close();
  await click('+ 새 대화');await page.locator('#concern').fill('탈퇴 시 삭제할 로컬 검증 기록');await click('이야기 시작하기');await click('뒤로 가기');await title('나의 대화');await click('마이페이지');await click('회원 탈퇴');
  page.once('dialog',dialog=>dialog.dismiss());await click('탈퇴 계속하기');assert.equal((await context.request.get(base+'/api/v1/me')).status(),200);
  page.once('dialog',dialog=>dialog.accept());await click('탈퇴 계속하기');await title('로그인');assert.equal((await context.request.get(base+'/api/v1/me')).status(),401);
  console.log('PASS: profile update, password verification/input retention, logout confirmation, login, ownership and final withdrawal');
}).catch(error=>{console.error(error);process.exitCode=1;});
