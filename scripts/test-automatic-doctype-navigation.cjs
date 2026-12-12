const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),ts=require('typescript');
function load(name){const file=path.join(__dirname,'../frontend/src/',name);const result=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},reportDiagnostics:true});assert.equal(result.diagnostics.length,0);const out={};new Function('exports',result.outputText)(out);return out;}
const {visibleHubs,unlistedNavigationTypes}=load('hubs.ts');
const {changesDocumentCatalogue}=load('api.ts');
const dt=(name,module,app='company',can_create=true)=>({name,module,app,can_create,is_submittable:false});
const declaration=(id,app,docs)=>({id,title:id,app,blurb:'',icon:'grid',color:'#123456',new_tab:true,groups:[{name:'Documents',doctypes:docs,reports:[]}]});
function where(types, name, definitions=[]){return visibleHubs(types,[],definitions).flatMap(x=>x.items.filter(i=>i.kind==='doctype'&&i.label===name).map(i=>({id:x.hub.id,...i})));}
const core=dt('Account','Finance','velora_erp'), custom=dt('Inspection Register','Finance');
const cases=[
 ['company document joins unique Finance hub',()=>{const r=where([core,custom],custom.name);assert.equal(r.length,1);assert.equal(r[0].id,'finance');assert.equal(r[0].section,'Custom Documents');assert.equal(r[0].href,'#/app/Inspection%20Register');}],
 ['module reassignment changes hub',()=>{const r=where([core,{...custom,module:'Quality Assurance'}],custom.name);assert.equal(r.length,1);assert(r[0].id.startsWith('company-module-'));}],
 ['ambiguous modules use separate module hub',()=>{const d=dt('Other Ledger','Finance','another');const r=where([core,d,custom],custom.name,[declaration('other-finance','another',[d.name])]);assert.equal(r.length,1);assert(r[0].id.startsWith('company-module-'));}],
 ['new app-owned DocType joins uniquely matched declared hub',()=>{const a=dt('Meter Reading','Retail','energyone'),b=dt('Meter Inspection','Retail','energyone');const r=where([a,b],b.name,[declaration('retail','energyone',[a.name])]);assert.equal(r.length,1);assert.equal(r[0].id,'retail');assert.equal(r[0].section,'Additional Documents');}],
 ['read-only document has no create shortcut',()=>{assert.equal(where([core,{...custom,can_create:false}],custom.name)[0].canCreate,false);}],
 ['archived or unreadable doc absent from metadata catalogue stays absent',()=>assert.deepEqual(where([core],custom.name),[])],
 ['branded navigation retains unlisted readable documents',()=>assert.deepEqual(unlistedNavigationTypes([core,custom,dt('Leave Application','HR')],[core.name]).map(t=>t.name),[custom.name])],
 ['creation, update, archive and restore trigger refresh; previews never do',()=>{for(const [m,p] of [['POST','/api/devtools/objects'],['PUT','/api/devtools/objects/Example'],['DELETE','/api/devtools/objects/Example'],['POST','/api/devtools/objects/Example/restore'],['POST','/api/devtools/objects/Example/restore-version'],['POST','/api/devtools/doctype-creator/create'],['POST','/api/metadata-extensions/import']])assert(changesDocumentCatalogue(m,p),p);assert(!changesDocumentCatalogue('POST','/api/devtools/objects/preview'));assert(!changesDocumentCatalogue('GET','/api/devtools/objects'));}],
];for(const [name,test] of cases){test();console.log('PASS',name);}console.log(`${cases.length} navigation tests passed`);
