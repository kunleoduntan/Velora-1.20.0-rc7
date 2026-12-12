const fs=require('node:fs'),assert=require('node:assert/strict'),ts=require('typescript');
function load(file,requires={}){const m={exports:{}};new Function('exports','module','require',ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText)(m.exports,m,k=>requires[k]);return m.exports;}
(async()=>{
 let scope='company-a',reads=0,resolver,fail=false;
 const api={get:()=>{reads++;if(fail)return Promise.reject(Error('temporary'));return new Promise(r=>resolver=r)}};
 const f=load('frontend/src/fetchFrom.ts',{'./api':{api,lookupContext:()=>scope,withTimeout:fn=>fn(new AbortController().signal)}});
 const meta={fields:[{fieldname:'item',options:'Item'},{fieldname:'title',fetch_from:'item.title'},{fieldname:'uom',fetch_from:'item.uom'}]};
 assert.deepEqual(f.clearedDependents(meta,'item'),{title:null,uom:null});
 let a=f.fetchedValues(meta,'item','A'),b=f.fetchedValues(meta,'item','A');assert.equal(reads,1);resolver({title:'Alpha'});assert.deepEqual(await a,{title:'Alpha',uom:null});assert.deepEqual(await b,{title:'Alpha',uom:null});console.log('PASS concurrent read coalescing and null clearing');
 fail=true;assert.deepEqual(await f.fetchedValues(meta,'item','A'),{});fail=false;a=f.fetchedValues(meta,'item','A');resolver({title:'Updated'});assert.equal((await a).title,'Updated');console.log('PASS failures retry and completed reads not stale cached');
 a=f.fetchedValues(meta,'item','A');const old=resolver;scope='company-b';b=f.fetchedValues(meta,'item','A');resolver({title:'Company B'});old({title:'Company A'});assert.deepEqual(await a,{});assert.equal((await b).title,'Company B');console.log('PASS company-switch stale response protection');
 const c=load('frontend/src/formPreview.ts');let click;const frm={meta:{name:'Employee Loan'},doc:{docstatus:0,amount:100},add_button:(l,fn)=>click=fn};c.serverPreviewButton(frm,'Employee Loan','Preview',async()=>({}),()=>{},()=>{});await click();assert.equal(c.previewIsStale(frm),false);frm.doc={...frm.doc,amount:200};assert.equal(c.previewIsStale(frm),true);c.resetPreviewState(frm);assert.equal(c.previewIsStale(frm),false);console.log('PASS preview invalidation and reset');
 let previewContext='company-a', calls=0, applied=0, previewClick, reject=false;
 const autoFrm={meta:{name:'Employee Loan'},doc:{docstatus:0,amount:100},preview_context:()=>previewContext,add_button:(_l,fn)=>previewClick=fn};
 c.serverPreviewButton(autoFrm,'Employee Loan','Preview',async()=>{calls++;if(reject)throw Error('invalid terms');return {};},()=>{applied++;},()=>{}, {autoRefresh:true});
 assert.equal(c.autoRefreshStalePreview(autoFrm),undefined);await previewClick();assert.equal(calls,1);
 autoFrm.doc={...autoFrm.doc,amount:200};await c.autoRefreshStalePreview(autoFrm);assert.equal(calls,2);assert.equal(c.previewIsStale(autoFrm),false);assert.equal(c.autoRefreshStalePreview(autoFrm),undefined);console.log('PASS opt-in refresh after first explicit preview');
 reject=true;autoFrm.doc={...autoFrm.doc,amount:300};await c.autoRefreshStalePreview(autoFrm);assert.equal(calls,3);assert.equal(c.previewIsStale(autoFrm),true);assert.equal(c.autoRefreshStalePreview(autoFrm),undefined);reject=false;await c.refreshStalePreview(autoFrm);assert.equal(calls,4);assert.equal(c.previewIsStale(autoFrm),false);console.log('PASS failed automatic preview avoids retry loop and supports explicit refresh');
 let finish; c.serverPreviewButton(autoFrm,'Employee Loan','Preview',()=>new Promise(r=>finish=r),()=>{applied++;},()=>{});const before=applied;const pending=previewClick();previewContext='company-b';finish({});await pending;assert.equal(applied,before);assert.equal(c.refreshStalePreview(autoFrm),undefined);console.log('PASS preview responses cannot cross company contexts');
 c.resetPreviewState(autoFrm);assert.equal(c.previewIsStale(autoFrm),false);assert.equal(c.autoRefreshStalePreview(autoFrm),undefined);console.log('PASS preview reset clears automatic refresh registration');
 let readOnlyClick, shown=0;const approved={meta:{name:'Payroll Run'},doc:{docstatus:0,approval_status:'Approved'},preview_context:()=>previewContext,add_button:(_l,fn)=>readOnlyClick=fn};
 c.serverPreviewButton(approved,'Payroll Run','Normal',async()=>({}),()=>shown++,()=>{});assert.equal(readOnlyClick,undefined);
 c.serverPreviewButton(approved,'Payroll Run','Saved preview',async()=>({}),()=>shown++,()=>{}, {readOnly:true});await readOnlyClick();assert.equal(shown,1);assert.equal(c.previewIsStale(approved),false);assert.equal(c.autoRefreshStalePreview(approved),undefined);console.log('PASS read-only preview of approved draft does not mark document fields current');
 console.log('9 reliability scenarios passed');
})().catch(e=>{console.error(e);process.exitCode=1});
