const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),ts=require('typescript'),vm=require('node:vm');
const js=ts.transpileModule(fs.readFileSync(path.join(__dirname,'../frontend/src/reportLayout.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
const out={};vm.runInThisContext('(function(exports){'+js+'\n})')(out);
const {isBlank,defaultLayout,normalizeLayout,blankColumns,visibleColumns,moveColumn,foldedRows,frozenOffsets}=out;
const columns=['name','empty','zero','false','space','late','debit','amount'].map(fieldname=>({fieldname,label:fieldname,fieldtype:'Data',total:fieldname==='amount'?'sum':'none'}));
const row=(type,indent,values)=>({type,indent,values});
const result={columns,rows:[row('header',0,{name:'group'}),row('data',1,{name:'a',zero:0,false:false,space:'  '}),row('data',1,{name:'b',late:'last'}),row('subtotal',0,{name:'subtotal'}),row('total',0,{name:'total'})]};
const keys=layout=>visibleColumns(result,layout).map(c=>c.fieldname);
const cases=[
 ['blank values exclude zeros and false',()=>{for(const v of [null,undefined,'',' \t'])assert(isBlank(v));for(const v of [0,false,'0',[],{}])assert(!isBlank(v));}],
 ['all rows and totals inspected',()=>assert.deepEqual([...blankColumns(result)].sort(),['amount','debit','empty','space'])],
 ['default hides empty nonessential fields',()=>assert.deepEqual(keys(defaultLayout()),['name','zero','false','late','debit','amount'])],
 ['explicit blank reveal and hide',()=>assert.deepEqual(keys({...defaultLayout(),visibility:{empty:true,late:false,name:false}}),['name','empty','zero','false','debit','amount'])],
 ['disable auto-hide',()=>assert.deepEqual(keys({...defaultLayout(),hideBlank:false}),columns.map(c=>c.fieldname))],
 ['no result rows preserve columns',()=>assert.equal(visibleColumns({...result,rows:[]},defaultLayout()).length,columns.length)],
 ['reorder retains first',()=>{assert.deepEqual(moveColumn(columns,[],'late','empty'),['name','late','empty','zero','false','space','debit','amount']);assert.deepEqual(moveColumn(columns,[],'late','name'),columns.map(c=>c.fieldname));}],
 ['stale corrupt preferences normalized',()=>{const p=normalizeLayout({order:['late','late','ghost'],visibility:{empty:true,zero:'false'},widths:{late:200,zero:-1}});assert.deepEqual(keys(p),['name','late','empty','zero','false','debit','amount']);assert.deepEqual(p.widths,{late:200});}],
 ['group collapse retains subtotal and total',()=>assert.deepEqual(foldedRows(result.rows,new Set([0])),[0,3,4])],
 ['nested collapse',()=>assert.deepEqual(foldedRows([row('header',0,{}),row('header',1,{}),row('data',2,{}),row('subtotal',1,{}),row('subtotal',0,{}),row('total',0,{})],new Set([1])),[0,1,3,4,5])],
 ['freeze leading columns and offsets',()=>{assert.deepEqual(frozenOffsets(['name','amount','late'],2,k=>k==='name'?120:80),{name:0,amount:120});assert.deepEqual(frozenOffsets(['name'],0,()=>100),{});assert.equal(normalizeLayout({freezeFirst:false}).freezeCount,0);assert.equal(normalizeLayout({freezeCount:3}).freezeCount,3);}],
 ['source unchanged',()=>{const before=JSON.stringify(result);keys({...defaultLayout(),order:['late']});foldedRows(result.rows,new Set([0]));assert.equal(JSON.stringify(result),before);}],
];for(const [name,test] of cases){test();console.log('PASS',name);}console.log(`${cases.length} report layout tests passed`);
// A capped width must not format the remaining rows, but late wide values still matter.
let calls=0;const long='X'.repeat(100);
const big={columns:[columns[0]],rows:[row('data',0,{name:long}),...Array.from({length:10000},()=>row('data',0,{name:'other'}))]};
assert.equal(out.reportColumnWidth(big,columns[0],v=>{calls++;return String(v)}),640);assert.equal(calls,1);
assert.equal(out.reportColumnWidth({...big,rows:[row('data',0,{name:'a'}),row('total',0,{name:long})]},columns[0],String),640);
const formats={};vm.runInThisContext('(function(exports){'+ts.transpileModule(fs.readFileSync(path.join(__dirname,'../frontend/src/format.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText+'\n})')(formats);
for(const ft of ['Currency','Int','Float','Percent'])for(const n of [-12345.678,0,1234.567,0.125]){const v=n===0?'-':ft==='Percent'?Math.abs(n*100).toLocaleString(undefined,{minimumFractionDigits:1,maximumFractionDigits:1})+'%':Math.abs(n).toLocaleString(undefined,ft==='Int'?{maximumFractionDigits:0}:{minimumFractionDigits:2,maximumFractionDigits:2});assert.equal(formats.formatReportValue(n,ft),n<0?`(${v})`:v)};
console.log('PASS bounded width scan and unchanged numeric formatting (2 additional cases)');
