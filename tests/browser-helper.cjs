const {spawn}=require('node:child_process');
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {chromium}=require('playwright-core');
const root=path.resolve(__dirname,'..');
async function withBrowser(test){
  const qa=path.join(root,'.qa');fs.mkdirSync(qa,{recursive:true});
  const temp=fs.mkdtempSync(path.join(qa,'browser-'));
  const child=spawn(process.env.PYTHON||'python',['-m','uvicorn','backend.server:app','--host','127.0.0.1','--port','0'],{cwd:root,windowsHide:true,env:{...process.env,DAON_DB:path.join(temp,'test.db'),DAON_DATABASE_URL:'',SUPABASE_URL:'',SUPABASE_PUBLISHABLE_KEY:'',DAON_STORAGE:'',VERCEL:'',OPENAI_API_KEY:''},stdio:['ignore','pipe','pipe']});
  let browser;
  try{
    const base=await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error('Local test server did not start')),15000);
      child.on('error',reject);child.on('exit',code=>{clearTimeout(timer);reject(Error('Test server exited '+code));});
      const read=data=>{const match=String(data).match(/http:\/\/127\.0\.0\.1:(\d+)/);if(match){clearTimeout(timer);resolve(match[0]);}};
      child.stdout.on('data',read);child.stderr.on('data',read);
    });
    const executablePath=process.env.CHROME_PATH||['C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe','/usr/bin/google-chrome','/usr/bin/chromium'].find(p=>fs.existsSync(p));
    if(!executablePath)throw Error('Set CHROME_PATH to an installed Chrome/Chromium executable.');
    browser=await chromium.launch({headless:true,executablePath});
    const context=await browser.newContext({viewport:{width:410,height:850}});
    const page=await context.newPage();const errors=[];page.on('pageerror',error=>errors.push(error.message));
    const click=async name=>{await page.getByRole('button',{name,exact:true}).click();await idle(page);};
    const title=async expected=>{await page.waitForFunction(text=>document.querySelector('.header h1')?.textContent===text,expected);};
    const snapshot=async name=>{fs.mkdirSync(path.join(qa,'results'),{recursive:true});await page.screenshot({path:path.join(qa,'results',name+'.png'),fullPage:true});};
    await page.goto(base);await title('로그인');
    // db: the temporary SQLite file the test server uses (for the counselor management command).
    await test({page,context,browser,base,click,title,snapshot,assert,db:path.join(temp,'test.db')});
    assert.deepEqual(errors,[],'No uncaught browser errors');
  }finally{
    if(browser)await browser.close();
    child.kill();await new Promise(resolve=>{if(child.exitCode!==null)return resolve();child.once('exit',resolve);setTimeout(resolve,3000);});
    const resolved=path.resolve(temp);
    if(path.dirname(resolved)===path.resolve(qa)&&path.basename(resolved).startsWith('browser-'))fs.rmSync(resolved,{recursive:true,force:true});
  }
}
async function idle(page){await page.waitForFunction(()=>document.querySelector('section')?.getAttribute('aria-busy')==='false');}
async function signup(page,click,email='browser@example.com'){
  await click('처음이신가요? 회원가입');await page.locator('#name').fill('목업 검증');await page.locator('#email').fill(email);await page.locator('#password').fill('password123');await page.locator('#passwordConfirmation').fill('password123');await click('회원가입');
}
module.exports={withBrowser,signup,idle};
