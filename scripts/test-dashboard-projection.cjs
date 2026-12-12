const assert=require('node:assert/strict'), fs=require('node:fs'),ts=require('typescript');
const source=fs.readFileSync('frontend/src/dashboardProjection.ts','utf8');const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;const m={};new Function('exports',code)(m);const project=m.dashboardProjection;
const tests={
 'single category distribution remains a pie':()=>{const p=project([{value:'Open',count:4}],'pie');assert.equal(p.kind,'pie');assert.equal(p.total,4);},
 'multiple series are never added into one pie':()=>{const p=project([{label:'Open',sales:4,purchase:7}],'pie');assert.equal(p.kind,'bar');assert.deepEqual(p.rows[0].values,[4,7]);},
 'missing, zero and negative values remain distinct':()=>{const p=project([{label:'One',a:-2,b:0},{label:'Two',b:3}],'line');assert.deepEqual(p.rows.map(r=>r.values),[[-2,0],[null,3]]);assert(p.signed);assert.equal(p.max,3);},
 'truncated source refuses incomplete pie':()=>{assert.equal(project(Array.from({length:31},(_,i)=>({value:i,count:1})),'pie').kind,'bar');},
 'zero denominator does not render pie':()=>{assert.equal(project([{value:'A',count:0}],'pie').kind,'bar');},
 'negative values do not produce a pie':()=>{assert.equal(project([{value:'A',count:-1},{value:'B',count:2}],'pie').kind,'bar');},
 'nonfinite and absent values remain missing':()=>{assert.deepEqual(project([{value:'A',count:NaN},{value:'B'}],'bar').rows.map(r=>r.values),[[null],[null]]);}
};for(const [name,test] of Object.entries(tests)){test();console.log('PASS',name)}console.log(`${Object.keys(tests).length} dashboard projection tests passed`);
