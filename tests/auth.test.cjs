const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('frontend/app.js', 'utf8');
const code = source.slice(source.indexOf('let configPromise;'), source.indexOf('function modeLabel'));
const store = new Map();
const calls = [];
let refreshFails = false;
const localStorage = {getItem: key => store.get(key) || null, setItem: (key, value) => store.set(key, value)};
const fetch = async (url, options = {}) => {
  calls.push({url, options});
  if (url === '/api/config') return {ok:true, json:async () => ({storage:'supabase', url:'https://test.supabase.co', publishable_key:'sb_publishable_test'})};
  if (url.endsWith('/auth/v1/signup')) return {ok:true, json:async () => ({access_token:'access-1', refresh_token:'refresh-1', expires_at:Math.floor(Date.now()/1000)+3600})};
  if (url.includes('/auth/v1/token?')) {
    if (refreshFails) return {ok:false};
    return {ok:true, json:async () => ({access_token:'access-2', refresh_token:'refresh-2', expires_at:Math.floor(Date.now()/1000)+3600})};
  }
  if (url === '/api/missions' || url.startsWith('/api/missions/')) return {ok:true, json:async () => ({missions:[]})};
  throw Error(`Unexpected URL ${url}`);
};
const notice = {textContent:''};
const context = {fetch, localStorage, $: () => notice, console, Date};
vm.createContext(context);
vm.runInContext(code + '\nthis.api = api;', context);
(async () => {
  await context.api('/api/missions', undefined, undefined, false);
  assert.equal(calls.filter(c => c.url.endsWith('/signup')).length, 0);
  await context.api('/api/missions');
  assert.equal(calls.filter(c => c.url.endsWith('/signup')).length, 1);
  await context.api('/api/missions/1', undefined, 'DELETE');
  assert.equal(calls.at(-1).options.headers.Authorization, 'Bearer access-1');
  assert.equal(calls.at(-1).options.method, 'DELETE');
  assert.equal(calls.at(-1).options.headers.Authorization, 'Bearer access-1');
  await context.api('/api/missions');
  assert.equal(calls.filter(c => c.url.endsWith('/signup')).length, 1);
  const saved = JSON.parse(store.get('daon-demo-session-v1'));
  saved.expires_at = 0; store.set('daon-demo-session-v1', JSON.stringify(saved));
  await context.api('/api/missions');
  assert.equal(calls.at(-1).options.headers.Authorization, 'Bearer access-2');
  const refreshed = JSON.parse(store.get('daon-demo-session-v1'));
  refreshed.expires_at = 0; store.set('daon-demo-session-v1', JSON.stringify(refreshed));
  refreshFails = true;
  await assert.rejects(context.api('/api/missions'));
  assert.equal(JSON.parse(store.get('daon-demo-session-v1')).refresh_token, 'refresh-2');
  assert.equal(calls.filter(c => c.url.endsWith('/signup')).length, 1);
  console.log('PASS: anonymous session reuse, refresh and safe failure');
})().catch(error => { console.error(error); process.exitCode = 1; });
