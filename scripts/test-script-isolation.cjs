const fs=require('node:fs'),assert=require('node:assert/strict'),ts=require('typescript');
const queue=[];const api={clientScript:()=>new Promise((resolve,reject)=>queue.push({resolve,reject}))};
const m={exports:{}};new Function('exports','module','require',ts.transpileModule(fs.readFileSync('frontend/src/clientScripts.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText)(m.exports,m,(p)=>p==='./api'?{api}:{});
const {loadScripts,resetScripts,trigger,velora}=m.exports;
const run=async()=>{
 let seen=[];const frm={set_intro:v=>seen.push(v)};
 let old=loadScripts('X','form');resetScripts();let next=loadScripts('X','form');
 queue[1].resolve('velora.ui.form.on("X",{refresh(frm){frm.set_intro("new")}})');await next;
 queue[0].resolve('velora.ui.form.on("X",{refresh(frm){frm.set_intro("old")}})');await old;
 trigger('X','refresh',frm);assert.deepEqual(seen,['new']);console.log('PASS stale company script ignored');
 resetScripts();old=loadScripts('X','form');resetScripts();next=loadScripts('X','form');queue[3].resolve('');await next;queue[2].reject(new Error('old company denied'));await old;assert.equal(loadScripts('X','form'),next);console.log('PASS stale failure cannot evict new company cache');
 resetScripts();next=loadScripts('X','form');queue[4].resolve('velora.ui.form.on("X",{refresh(frm){frm.set_intro("partial")}});velora.listview_settings.X={};throw Error("broken")');const log=console.error;console.error=()=>{};await next;console.error=log;seen=[];trigger('X','refresh',frm);assert.deepEqual(seen,[]);assert.equal(velora.listview_settings.X,undefined);console.log('PASS failed script registration rolls back');
 resetScripts();next=loadScripts('X','form');queue[5].reject(new Error('network'));await assert.rejects(next,/network/);next=loadScripts('X','form');queue[6].resolve('');await next;console.log('PASS current failure permits retry');
 console.log('4 script isolation scenarios passed');
};run().catch(e=>{console.error(e);process.exitCode=1});
