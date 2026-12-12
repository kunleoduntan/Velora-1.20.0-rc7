/** Compile trusted application-local TypeScript alongside DocType metadata.
 * Run during source preparation, not during an authenticated web request. */
const fs=require('node:fs'),path=require('node:path'),ts=require('typescript'),crypto=require('node:crypto');
const marker='// Velora generated from DocType TypeScript; do not edit. ';
const roots=process.argv.slice(2).length?process.argv.slice(2):['apps','velora_notify','velora_search'];
const plans=[];
function walk(dir){
 for(const entry of fs.readdirSync(dir,{withFileTypes:true})){
  const p=path.join(dir,entry.name); if(entry.isSymbolicLink())continue;
  if(entry.isDirectory()){if(!['node_modules','.git','__pycache__','dist','build'].includes(entry.name))walk(p);continue;}
  if(!entry.name.endsWith('.ts')||entry.name.endsWith('.d.ts')||path.basename(path.dirname(dir))!=='doctype')continue;
  const stem=path.basename(dir); if(![stem+'.ts',stem+'_list.ts'].includes(entry.name)||!fs.existsSync(path.join(dir,stem+'.json')))continue;
  const source=fs.readFileSync(p,'utf8'),target=p.slice(0,-3)+'.js';
  const sf=ts.createSourceFile(p,source,ts.ScriptTarget.ES2020,true);
  if(ts.isExternalModule(sf))throw Error(`${p}: module imports/exports require a bundled frontend app`);
  const result=ts.transpileModule(source,{fileName:p,compilerOptions:{target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.None,alwaysStrict:true},reportDiagnostics:true});
  const errors=(result.diagnostics||[]).filter(d=>d.category===ts.DiagnosticCategory.Error);
  if(errors.length)throw Error(`${p}: ${errors.map(d=>ts.flattenDiagnosticMessageText(d.messageText,' ')).join('; ')}`);
  if(fs.existsSync(target)&&!fs.readFileSync(target,'utf8').startsWith(marker))throw Error(`${target}: refusing to overwrite handwritten JavaScript`);
  const hash=crypto.createHash('sha256').update(source).digest('hex');
  // isolate local declarations between scripts; API registrations remain on global velora.
  plans.push([target,marker+hash+'\n;(()=>{\n'+result.outputText+'\n})();\n']);
 }
}
for(const root of roots)if(fs.existsSync(root))walk(root);
for(const [target,code] of plans)fs.writeFileSync(target,code);
console.log(`Compiled ${plans.length} DocType-local TypeScript scripts`);
