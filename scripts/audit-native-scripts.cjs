// Check the actual deployed local form/list scripts and their metadata ownership.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const roots=[...fs.readdirSync('apps').map(x=>path.join('apps',x,x)),'velora_notify','velora_search'];
const files=[];function walk(p){if(!fs.existsSync(p))return;for(const e of fs.readdirSync(p,{withFileTypes:true})){const f=path.join(p,e.name);if(e.isDirectory()&&!['__pycache__','node_modules'].includes(e.name))walk(f);else if(e.isFile())files.push(f);}}roots.forEach(walk);
const meta=new Map();for(const f of files.filter(f=>f.includes('/doctype/')&&f.endsWith('.json')&&path.basename(f,'.json')===path.basename(path.dirname(f)))){const d=JSON.parse(fs.readFileSync(f));if(d.fields&&d.name)meta.set(d.name,{...d,file:f});}
const inventory={form:0,list:0,component:0};
for(const f of files.filter(f=>f.includes('/doctype/')&&f.endsWith('.js'))){const stem=path.basename(f,'.js'),base=stem.replace(/_(list|component)$/,'');const d=[...meta.values()].find(d=>d.file===path.join(path.dirname(f),base+'.json'));assert.ok(d,`orphan: ${f}`);const type=stem.endsWith('_component')?'component':stem.endsWith('_list')?'list':'form';inventory[type]++;const code=fs.readFileSync(f,'utf8');const run=new Function('velora',code);if(type==='component')continue;const registrations=[];const settings={};const velora={ui:{form:{on(name,events){assert.ok(meta.has(name),`${f}: unknown target ${name}`);assert.ok(Object.values(events).every(x=>typeof x==='function'),`${f}: invalid event`);registrations.push(name);}}},listview_settings:settings,calc:{}};
 run(velora);if(type==='form')assert.ok(registrations.includes(d.name),`${f}: expected ${d.name}`);else assert.ok(Object.hasOwn(settings,d.name),`${f}: missing list settings for ${d.name}`);
}
console.log(JSON.stringify({metadata:meta.size,local_scripts:inventory},null,2));
