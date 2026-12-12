const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),cp=require('node:child_process'),vm=require('node:vm');
const root=fs.mkdtempSync(path.join(os.tmpdir(),'velora-ts-')),dir=path.join(root,'module','doctype','invoice');fs.mkdirSync(dir,{recursive:true});
const compile=()=>cp.spawnSync(process.execPath,[path.join(__dirname,'compile-doctype-scripts.cjs'),root],{encoding:'utf8'});
const source=path.join(dir,'invoice.ts'),target=path.join(dir,'invoice.js');
try{
 fs.writeFileSync(path.join(dir,'invoice.json'),'{}');
 fs.writeFileSync(source,'const qty: number=3; velora.ui.form.on("Invoice",{refresh(frm: any){frm.total=qty*4;}});');
 fs.writeFileSync(path.join(dir,'invoice_list.ts'),'const title: string="Invoices"; velora.listview_settings.Invoice={title};');
 let r=compile();assert.equal(r.status,0,r.stderr);const velora={ui:{form:{on:(name,events)=>{const frm={};events.refresh(frm);assert.equal(frm.total,12);}}},listview_settings:{}};
 vm.runInNewContext(fs.readFileSync(target,'utf8')+'\n'+fs.readFileSync(path.join(dir,'invoice_list.js'),'utf8'),{velora});assert.equal(velora.listview_settings.Invoice.title,'Invoices');console.log('PASS native form and list compiled and executed');
 fs.writeFileSync(target,'// handwritten');assert.notEqual(compile().status,0);assert.equal(fs.readFileSync(target,'utf8'),'// handwritten');console.log('PASS handwritten JS protected');
 fs.unlinkSync(target);fs.writeFileSync(source,'import {x} from "external";');assert.notEqual(compile().status,0);assert(!fs.existsSync(target));console.log('PASS module import rejected');
 fs.writeFileSync(source,'const x: =');assert.notEqual(compile().status,0);assert(!fs.existsSync(target));console.log('PASS invalid TypeScript rejected');
}finally{fs.rmSync(root,{recursive:true,force:true});}
