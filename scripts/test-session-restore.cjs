const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const src = path.join(__dirname, '../frontend/src/api.ts');
const result = ts.transpileModule(fs.readFileSync(src,'utf8'), {compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},reportDiagnostics:true});
assert.equal(result.diagnostics.length,0);
const out = {};
new Function('exports',result.outputText)(out);
const store=()=>{const m=new Map();return {getItem:k=>m.get(k)??null,setItem:(k,v)=>m.set(k,String(v)),removeItem:k=>m.delete(k)}};
global.localStorage=store(); global.sessionStorage=store(); global.window=new EventTarget();
const profile={user:{email:'user@example.test'},companies:[{id:'COMP-001',status:'active'}]};
const json=(data,status=200)=>new Response(JSON.stringify(data),{status});
const ok=data=>json({data});
function mock(config,me){let calls=[];global.fetch=async(url,opts)=>{calls.push({url,opts}); if(url==='/api/auth/config')return config(opts); if(url==='/api/auth/me')return me(opts); throw Error('unexpected request '+url);};return calls;}
const pwd=()=>ok({mode:'password'});
const tests=[
['pending authenticated profile remains unresolved until session is verified',async()=>{let resolve;let finished=false;const p=new Promise(r=>resolve=r);const calls=mock(pwd,()=>p);sessionStorage.setItem('velora.company','COMP-001');const run=out.restoreDeskSession().then(v=>{finished=true;return v;});while(calls.length<2)await new Promise(r=>setImmediate(r));assert.equal(finished,false);assert.equal(calls[1].opts.credentials,'same-origin');assert.equal(calls[1].opts.cache,'no-store');assert.equal(calls[1].opts.headers['X-Velora-Company'],'COMP-001');assert(!('X-Velora-User' in calls[1].opts.headers));resolve(ok(profile));assert.deepEqual(await run,{mode:'password',profile,signedIn:true});assert.equal(sessionStorage.getItem('velora.company'),'COMP-001');assert(calls.every(c=>c.url!='/api/auth/login'));}],
['expired session returns signed out only after 401',async()=>{mock(pwd,()=>json({error:'AuthenticationRequired'},401));assert.deepEqual(await out.restoreDeskSession(),{mode:'password',profile:null,signedIn:false});}],
['temporary failure does not become sign-out; retry can restore',async()=>{mock(pwd,()=>json({error:'Unavailable'},502));await assert.rejects(out.restoreDeskSession(),e=>e.status===502);mock(pwd,()=>ok(profile));assert.equal((await out.restoreDeskSession()).signedIn,true);}],
['failed auth config does not use stale developer identity',async()=>{out.setAuthMode('password');out.setSession({user:'stale',roles:'System Manager'});const calls=mock(()=>json({},503),()=>ok(profile));await assert.rejects(out.restoreDeskSession(),e=>e.status===503);assert.equal(out.getAuthMode(),'password');assert.equal(calls.length,1);}],
['malformed config fails closed',async()=>{mock(()=>ok({mode:'unknown'}),()=>ok(profile));await assert.rejects(out.restoreDeskSession(),/Invalid sign-in configuration/);}],
['explicit developer configuration preserves developer support',async()=>{const calls=mock(()=>ok({mode:'developer'}),()=>ok(profile));assert.deepEqual(await out.restoreDeskSession(),{mode:'developer',profile:null,signedIn:true});assert.equal(calls.length,1);out.setSession(null);assert.equal((await out.restoreDeskSession()).signedIn,false);}],
['malformed successful profile rejected',async()=>{mock(pwd,()=>ok({}));await assert.rejects(out.restoreDeskSession(),/Invalid session response/);}],
['cancelled initialization cannot publish profile or emit unauthorized event',async()=>{let resolve;let unauthorized=0;const listener=()=>unauthorized++;window.addEventListener('velora:unauthorized',listener);const c=new AbortController();const calls=mock(pwd,()=>new Promise(r=>resolve=r));const run=out.restoreDeskSession(c.signal);while(calls.length<2)await new Promise(r=>setImmediate(r));c.abort();resolve(json({error:'AuthenticationRequired'},401));await assert.rejects(run,e=>e.name==='AbortError');assert.equal(unauthorized,0);window.removeEventListener('velora:unauthorized',listener);}],
];
(async()=>{for(const [name,run] of tests){await run();console.log('PASS',name);}console.log(`${tests.length} session restoration tests passed`);})().catch(e=>{console.error(e);process.exitCode=1});
