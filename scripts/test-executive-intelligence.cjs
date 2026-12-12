const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),ts=require('typescript');
function load(file){const p=path.join(__dirname,'../frontend/src',file);const t=ts.transpileModule(fs.readFileSync(p,'utf8'),{fileName:p,compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},reportDiagnostics:true});assert.equal(t.diagnostics.length,0);const out={};new Function('exports','require',t.outputText)(out,()=>{throw Error('unexpected runtime dependency')});return out;}
const E=load('executiveIntelligence.ts'),V=load('visualisation.ts');
const period={from:'2026-12-01',to:'2026-12-03'};
const f=(fieldname,fieldtype='Date',required=false)=>({fieldname,fieldtype,required});
const d=(name,filters)=>({name,filters});
const mod={id:'hr',reports:['Headcount Analysis','Attendance Summary','Recruitment Pipeline','Another','Extra'].map(name=>({name}))};
const result=(name,company='A',currency='NGN',summary=[])=>({report_name:name,company,currency,summary});
const metrics=[{label:'Closing headcount',value:0,fieldtype:'Int'},{label:'Turnover %',value:5,fieldtype:'Percent'}];
const cases=[
['defaults use only permitted names',()=>assert.deepEqual(E.defaultExecutiveReports({...mod,reports:[{name:'Headcount Analysis'}]}),['Headcount Analysis'])],
['selection rejects unlisted and duplicate reports, bounded at four',()=>assert.deepEqual(E.permittedSelection(mod,['Hidden','Another','Another','Extra','Attendance Summary','Headcount Analysis','Recruitment Pipeline']),['Another','Extra','Attendance Summary','Headcount Analysis'])],
['valid dates and prior period equal inclusive length',()=>assert.deepEqual(E.previousPeriod(period),{from:'2026-11-28',to:'2026-11-30'})],
['invalid calendar day and reversed period rejected',()=>{assert(!E.validPeriod({from:'2026-02-30',to:'2026-03-03'}));assert(!E.validPeriod({from:'2026-12-05',to:'2026-12-03'}));}],
['bounded time range',()=>assert(!E.validPeriod({from:'2024-01-01',to:'2026-12-03'}))],
['known period reports get native date filters',()=>assert.deepEqual(E.executiveFilters(d('Headcount Analysis',[f('from_date'),f('to_date')]),period),{filters:{from_date:period.from,to_date:period.to},periodApplied:true})],
['unknown report date filters never guessed',()=>assert.deepEqual(E.executiveFilters(d('Custom',[f('from_date'),f('to_date')]),period),{filters:{},periodApplied:false})],
['required filters without default fail closed',()=>assert.equal(E.executiveFilters(d('Custom',[f('account','Link',true)]),period),null)],
['required as-of report is not coerced to period',()=>assert.equal(E.executiveFilters(d('Stock Balance',[f('to_date','Date',true)]),period),null)],
['native previous value preserves zero',()=>assert.deepEqual(E.comparableSummary(result('Headcount Analysis','A','NGN',metrics),result('Headcount Analysis','A','NGN',metrics)),[{label:'Closing headcount',previous:0,fieldtype:'Int'},{label:'Turnover %',previous:5,fieldtype:'Percent'}])],
['no comparison across companies or currencies',()=>{const c=result('Headcount Analysis','A','NGN',metrics);assert.deepEqual(E.comparableSummary(c,result('Headcount Analysis','B','NGN',metrics)),[]);assert.deepEqual(E.comparableSummary(c,result('Headcount Analysis','A','USD',metrics)),[]);}],
['no inferred comparison for payroll overlap',()=>assert(!E.canCompare('Payroll Cost Analysis'))],
['duplicate and missing summary measures not compared',()=>assert.deepEqual(E.comparableSummary(result('Headcount Analysis','A','NGN',metrics),result('Headcount Analysis','A','NGN',[metrics[0],metrics[0]])),[])],
['numeric missing not zero',()=>{for(const x of [null,'',false,undefined,'NaN',Infinity])assert.equal(E.numericValue(x),null);assert.equal(E.numericValue('0'),0)}],
['donut complete positive partition',()=>assert.deepEqual(E.donutSlices([{label:'A',values:[3]},{label:'B',values:[1]}],2).map(x=>x.share),[75,25])],
['donut disallows subset, duplicate labels, negatives, null and all zero',()=>{for(const [rows,total] of [[[{label:'A',values:[1]}],2],[[{label:'A',values:[1]},{label:'A',values:[2]}],2],[[{label:'A',values:[-1]}],1],[[{label:'A',values:[null]}],1],[[{label:'A',values:[0]}],1]])assert.equal(E.donutSlices(rows,total),null)}],
['line gaps do not interpolate missing data',()=>assert.deepEqual(E.lineSegments([1,0,null,-2]),[[{index:0,value:1},{index:1,value:0}],[{index:3,value:-2}]])],
['native CareMatrix report uses exact registered name',()=>{const name='CareMatrix Appointment Activity';const p=V.reportProjection(name,{report_name:name,columns:[{fieldname:'group',fieldtype:'Data'},{fieldname:'count',fieldtype:'Int'}],rows:[{type:'data',values:{group:'Completed',count:5}}]});assert.equal(p.mode,'donut');assert.equal(p.rows[0].values[0],5);}],
['trend uses monthly report rows and signed values',()=>{const name='Sales and Purchases Trend';const p=V.reportProjection(name,{report_name:name,columns:[{fieldname:'month',fieldtype:'Data'},{fieldname:'sales',fieldtype:'Currency'},{fieldname:'purchases',fieldtype:'Currency'}],rows:[{type:'data',values:{month:'Jan 2026',sales:-1,purchases:0}}]});assert.equal(p.mode,'line');assert.deepEqual(p.rows[0].values,[-1,0]);}],
['native grand total is copied without summing display rows',()=>{const r={report_name:'Trial Balance',summary:[],columns:[{fieldname:'period_debit',label:'Period Debit',fieldtype:'Currency'}],rows:[{type:'data',values:{period_debit:100}},{type:'subtotal',values:{period_debit:100}},{type:'total',values:{period_debit:150}}]};assert.deepEqual(E.executiveSummary(r),[{label:'Period Debit',value:150,fieldtype:'Currency'}]);assert.deepEqual(E.executiveSummary({...r,rows:r.rows.slice(0,2)}),[]);}],
];for(const [name,test] of cases){test();console.log('PASS',name)}console.log(`${cases.length} executive intelligence tests passed`);
const bridge={report_name:'Cash Outlook',columns:['net','run'].map(fieldname=>({fieldname,fieldtype:'Currency'})),rows:['Overdue','Due in 0-30 days','Due in 31-60 days','Due in 61-90 days','Due later'].map((when,i)=>({type:'data',values:{when,net:[10,-15,0,2,3][i],run:[10,-5,-5,-3,0][i]}}))};
const stageNames=['Applied','Screening','Shortlisted','Assessment','Interview','Reference Check','Offer','Hired','Rejected','Withdrawn'];
const stages={report_name:'Recruitment Pipeline',columns:stageNames.map((label,i)=>({fieldname:`s${i}`,label,fieldtype:'Int'})),rows:[{type:'total',values:{total:10,...Object.fromEntries(stageNames.map((_,i)=>[`s${i}`,1]))}}]};
const extras=[
 ['private layout revalidates report catalogue and widths',()=>assert.deepEqual(JSON.parse(JSON.stringify(E.executiveLayout(mod,{order:['Hidden','Another','Another','Extra'],widths:{Another:2,Extra:3,Hidden:1}}))),{order:['Another','Extra'],widths:{Another:2}})],
 ['layout preserves intentional empty selection',()=>assert.equal(E.executiveLayout(mod,{order:[]}).order.length,0)],
 ['widget move preserves other items',()=>assert.deepEqual(E.moveWidget(['a','b','c'],'b',-1),['b','a','c'])],
 ['out of range move has no effect',()=>assert.deepEqual(E.moveWidget(['a','b'],'a',-1),['a','b'])],
 ['bridge uses native cumulative balances incl negative and zero',()=>assert.deepEqual(E.cashExposureBridge(bridge).map(p=>[p.start,p.end]),[[0,10],[10,-5],[-5,-5],[-5,-3],[-3,0]])],
 ['incomplete or reordered bridge rejected',()=>{assert.equal(E.cashExposureBridge({...bridge,rows:bridge.rows.slice(1)}),null);assert.equal(E.cashExposureBridge({...bridge,rows:[...bridge.rows].reverse()}),null)}],
 ['inconsistent cumulative bridge rejected',()=>assert.equal(E.cashExposureBridge({...bridge,rows:bridge.rows.map((r,i)=>i===1?{...r,values:{...r.values,run:20}}:r)}),null)],
 ['recruitment snapshot stage totals verified',()=>assert.equal(E.recruitmentStages(stages).length,10)],
 ['stage counts must reconcile',()=>assert.equal(E.recruitmentStages({...stages,rows:[{type:'total',values:{...stages.rows[0].values,total:11}}]}),null)],
 ['energy measurement status exact report name',()=>{const name='Tank Measurement Status';const p=V.reportProjection(name,{report_name:name,columns:[{fieldname:'label',fieldtype:'Data'},{fieldname:'m_0',fieldtype:'Int'}],rows:[{type:'data',values:{label:'Approved',m_0:2}}]});assert.equal(p.mode,'donut');assert.equal(p.rows[0].values[0],2)}],
 ['pharmacy activity counts not monetary amount',()=>{const name='CareMatrix Pharmacy Activity';const p=V.reportProjection(name,{report_name:name,columns:[{fieldname:'group',fieldtype:'Data'},{fieldname:'count',fieldtype:'Int'},{fieldname:'amount',fieldtype:'Currency'}],rows:[{type:'data',values:{group:'Complete',count:3,amount:200}}]});assert.deepEqual(p.rows[0].values,[3])}]
];for(const [name,test] of extras){test();console.log('PASS',name)}console.log(`${extras.length} additional module-intelligence tests passed`);

assert.deepEqual(E.targetProgress(125,100),{percent:125,arc:100});
assert.deepEqual(E.targetProgress(0,100),{percent:0,arc:0});
for(const args of [[null,100],[1,0],[-1,100],[1,""],[1,-2],[false,4]])assert.equal(E.targetProgress(...args),null);
console.log('3 personal target test groups passed');
const statement={columns:[{code:'ACT',caption:'Actual',type:'actual',period_label:'December'},{code:'TXT',type:'text'}],rows:[{code:'PROFIT',description:'Profit',type:'formula',values:{ACT:-200}},{code:'ZERO',description:'Zero',type:'account',values:{ACT:0}},{code:'MISSING',type:'account',values:{ACT:null}},{code:'H',type:'heading',values:{ACT:99}}]};
const rc4=[
 ['statement metric uses exact signed and zero native cells',()=>assert.deepEqual(E.statementMetrics(statement,'ACT',['PROFIT','ZERO','MISSING','H','PROFIT']).map(x=>[x.code,x.value]),[['PROFIT',-200],['ZERO',0]])],
 ['statement rejects missing and text columns',()=>{assert.deepEqual(E.statementMetrics(statement,'TXT',['PROFIT']),[]);assert.deepEqual(E.statementMetrics(statement,'NO',['PROFIT']),[])}],
 ['statement rejects duplicate row or column codes',()=>{assert.deepEqual(E.statementMetrics({...statement,rows:[...statement.rows,statement.rows[0]]},'ACT',['PROFIT']),[]);assert.deepEqual(E.statementMetrics({...statement,columns:[...statement.columns,statement.columns[0]]},'ACT',['PROFIT']),[])}],
 ['drag reorder only existing selected reports',()=>{assert.deepEqual(E.dropWidget(['a','b','c'],'a','c'),['b','c','a']);assert.deepEqual(E.dropWidget(['a','b'],'external','b'),['a','b']);assert.deepEqual(E.dropWidget(['a','b'],'b','a'),['b','a'])}],
 ['hospital invoice counts retain currency labels without aggregating money',()=>{const n='CareMatrix Invoice Activity';const p=V.reportProjection(n,{report_name:n,columns:[{fieldname:'group',fieldtype:'Data'},{fieldname:'count',fieldtype:'Int'}],rows:[{type:'data',values:{group:'Paid',currency:'USD',count:2,amount:90}},{type:'data',values:{group:'Paid',currency:'NGN',count:1,amount:100}}]});assert.deepEqual(p.rows,[{label:'Paid · USD',values:[2]},{label:'Paid · NGN',values:[1]}]);}],
 ['grouped operational charts preserve parent labels and omit subtotals',()=>{const n='Operational Exception Severity';const p=V.reportProjection(n,{report_name:n,columns:[{fieldname:'label',fieldtype:'Data'},{fieldname:'m_0',fieldtype:'Int'}],rows:[{type:'header',values:{label:'High'}},{type:'data',values:{label:'Open',m_0:2}},{type:'subtotal',values:{label:'Total High',m_0:2}},{type:'header',values:{label:'Low'}},{type:'data',values:{label:'Open',m_0:1}}]});assert.deepEqual(p.rows,[{label:'High · Open',values:[2]},{label:'Low · Open',values:[1]}]);}],
 ['stock age projection uses days not mixed quantities',()=>{const n='Stock Ageing';const p=V.reportProjection(n,{report_name:n,columns:[{fieldname:'item_code',fieldtype:'Link'},{fieldname:'oldest_days',fieldtype:'Int'}],rows:[{type:'data',values:{item_code:'A',warehouse:'W',oldest_days:25,on_hand:99}}]});assert.deepEqual(p.rows,[{label:'A · W',values:[25]}]);}],
 ['supplier lead-time comparison does not mix currencies',()=>{const n='Quotation Comparison';const p=V.reportProjection(n,{report_name:n,columns:[{fieldname:'item_code',fieldtype:'Link'},{fieldname:'lead_time_days',fieldtype:'Int'}],rows:[{type:'data',values:{item_code:'A',supplier:'S',quotation:'Q',lead_time_days:3,rate:150}}]});assert.deepEqual(p.rows,[{label:'A · S · Q',values:[3]}]);}],
];for(const [name,test] of rc4){test();console.log('PASS',name)}console.log(`${rc4.length} rc4 tests passed`);
const rc5=[
 ['presets use only authorised reports',()=>assert.deepEqual(E.executivePresets({...mod,reports:[{name:'Headcount Analysis'},{name:'Leave Utilisation'},{name:'Hidden'}]}),[{label:'Workforce and recruitment',order:['Headcount Analysis','Leave Utilisation']},{label:'People development and retention',order:['Leave Utilisation']}])],
 ['unknown module names do not gain presets',()=>{for(const id of ['projects','constructor','__proto__','module:custom']){assert.deepEqual(E.executivePresets({...mod,id}),[]);assert.deepEqual(E.defaultExecutiveReports({...mod,id}),[])}}],
 ['height persistence bounded to selected widgets',()=>assert.deepEqual(JSON.parse(JSON.stringify(E.executiveLayout(mod,{order:['Another','Extra','Hidden'],heights:{Another:480,Extra:500,Hidden:640},widths:{Another:2}}))),{order:['Another','Extra'],widths:{Another:2},heights:{Another:480}})],
 ['auto height omitted and invalid height rejected',()=>{for(const h of ['320',-1,500,Infinity,true])assert(!E.validWidgetHeight(h));assert(E.validWidgetHeight(0));assert.deepEqual(JSON.parse(JSON.stringify(E.executiveLayout(mod,{order:['Another'],heights:{Another:0}}))),{order:['Another'],widths:{}})}],
 ['foreground refresh waits for initial run and never schedules while busy or hidden',()=>{assert.equal(E.refreshDelay(5,true,false,true),300000);assert.equal(E.refreshDelay(15,true,false,true),900000);for(const args of [[0,true,false,true],[1,true,false,true],[5,false,false,true],[5,true,true,true],[5,true,false,false],['5',true,false,true]])assert.equal(E.refreshDelay(...args),null)}],
 ['leave period semantics explicitly passed through',()=>assert(E.executiveFilters(d('Leave Utilisation',[f('from_date'),f('to_date')]),period).periodApplied)],
 ['leave overlap not represented as period comparison',()=>assert(!E.canCompare('Leave Utilisation'))],
 ['HMO denial chart uses counts not monetary totals',()=>{const n='HMO Denial Analysis';const p=V.reportProjection(n,{report_name:n,columns:[{fieldname:'hmo',fieldtype:'Link'},{fieldname:'claims',fieldtype:'Int'}],rows:[{type:'data',values:{hmo:'H',category:'Missing',claims:2,denied:400}}]});assert.deepEqual(p.rows,[{label:'H · Missing',values:[2]}]);}],
 ['expired stock days remain negative',()=>{const n='Batch Expiry';const p=V.reportProjection(n,{report_name:n,columns:[{fieldname:'item_code',fieldtype:'Link'},{fieldname:'days_left',fieldtype:'Int'}],rows:[{type:'data',values:{item_code:'I',warehouse:'W',batch:'B',days_left:-2}}]});assert.deepEqual(p.rows,[{label:'I · W · B',values:[-2]}]);}],
 ['project widgets do not expose missing or unrelated records',()=>{const m=V.visualModules([{name:'Project',app:'velora_projectone',module:'ProjectOne'},{name:'Project Task',app:'velora_projectone',module:'ProjectOne'},{name:'Project Risk',app:'velora_erp',module:'Finance'}],[]).find(m=>m.id==='projects');assert.deepEqual(m.widgets.map(w=>w.target),['Project','Project Task','Project','Project Task']);}]
];for(const [name,test] of rc5){test();console.log('PASS',name)}console.log(`${rc5.length} rc5 tests passed`);
const nativeCompare={...statement,columns:[...statement.columns,{code:'BUDGET',caption:'Approved budget column',type:'budget',period_label:'December'}],rows:statement.rows.map(r=>({...r,bold:r.code==='PROFIT'||r.code==='H',values:{...r.values,BUDGET:r.code==='PROFIT'?0:null}}))};
assert.deepEqual(E.highlightedStatementRows(nativeCompare,'ACT'),['PROFIT']);
assert.deepEqual(E.statementComparison(nativeCompare,'ACT','BUDGET',['PROFIT','ZERO']).map(x=>[x.code,x.value]),[['PROFIT',0]]);
assert.deepEqual(E.statementComparison(nativeCompare,'ACT','ACT',['PROFIT']),[]);
console.log('3 native statement comparison tests passed');
const rc6Cases=[
 ['company layout revalidates permissions on load',()=>assert.deepEqual(JSON.parse(JSON.stringify(E.executiveLayout(mod,{order:['Another','Restricted'],widths:{Another:2,Restricted:1},heights:{Another:320,Restricted:640}}))),{order:['Another'],widths:{Another:2},heights:{Another:320}})],
 ['admin and project presets use only authorised registered reports',()=>{for(const [id,name] of [['administration','Admin Request Status'],['projects','Project Portfolio Status']]){const module={id,reports:[{name}]};assert.deepEqual(E.defaultExecutiveReports(module),[name]);assert.deepEqual(E.executivePresets(module)[0].order,[name]);}}],
 ['new project summary chart excludes totals and preserves grouped labels',()=>{const name='Project Task Status';const p=V.reportProjection(name,{report_name:name,columns:[{fieldname:'label',fieldtype:'Data'},{fieldname:'m_0',fieldtype:'Int'}],rows:[{type:'header',values:{label:'High'}},{type:'data',values:{label:'Open',m_0:2}},{type:'subtotal',values:{label:'High',m_0:2}}]});assert.deepEqual(p.rows,[{label:'High · Open',values:[2]}]);assert.equal(p.totalRows,1);}],
 ['large report chart allocates only bounded projection and discloses full count',()=>{const name='Admin Request Status';const p=V.reportProjection(name,{report_name:name,columns:[{fieldname:'label',fieldtype:'Data'},{fieldname:'m_0',fieldtype:'Int'}],rows:Array.from({length:10001},(_,i)=>({type:'data',values:{label:String(i),m_0:i}}))});assert.equal(p.rows.length,12);assert.equal(p.totalRows,10001);assert.equal(p.rows[0].values[0],0);}],
];for(const [name,test] of rc6Cases){test();console.log('PASS',name)}console.log(`${rc6Cases.length} rc6 checks passed`);
assert.deepEqual(E.executiveSummary({report_name:'Project Portfolio Status',summary:[],columns:[{fieldname:'m_0',label:'Records',fieldtype:'Int'}],rows:[{type:'data',values:{m_0:1}},{type:'total',values:{m_0:8}}]}),[{label:'Records',fieldtype:'Int',value:8}]);
console.log('PASS project KPI copies authoritative grand total');
for(const [name,extra] of [['CareMatrix Financial Event Reconciliation','currency'],['CareMatrix Stock Issue Activity','medication']]){
 const result={report_name:name,columns:[{fieldname:'group',fieldtype:'Data'},{fieldname:'count',fieldtype:'Int'},{fieldname:'amount',fieldtype:'Currency'}],rows:[{type:'data',values:{group:'Issued',count:2,amount:999,[extra]:'A'}},{type:'data',values:{group:'Issued',count:1,amount:12,[extra]:'B'}}]};
 const p=V.reportProjection(name,result);assert.deepEqual(p.rows,[{label:'Issued · A',values:[2]},{label:'Issued · B',values:[1]}]);
}
console.log('2 healthcare reconciliation projections passed (no mixed money or medication quantities)');
assert.deepEqual(E.executivePresets({id:'energyone',reports:[{name:'Maintenance Request Summary'}]}).map(x=>x.order),[['Maintenance Request Summary']]);
console.log('PASS EnergyOne reliability preset respects catalogue');
