import { askConfirm } from "../ui/ask";
import { useEffect, useRef, useState } from "react";
import { api, clearCaches, errorMessage } from "../api";
import ScriptManager from "./ScriptManager";
import CustomizeForm from "./CustomizeForm";

type FieldRow = { fieldname: string; label: string; fieldtype: string; options?: string | string[]; [key: string]: unknown };
type Definition = Record<string, unknown> & { name: string; module: string; fields: FieldRow[]; permissions?: Record<string, unknown>[] };
type CatalogueRow = { name: string; module: string; app: string; is_child: boolean; hidden: boolean; is_submittable: boolean };
type ManagedObject = CatalogueRow & { definition: Definition; revision: string };
type Payload = { company: string; objects: ManagedObject[]; archived: { deleted_on?: string; definition?: Definition }[]; conflicts?: { name: string; reason: string }[] };
const types = ["Data", "Text", "Int", "Float", "Currency", "Check", "Date", "Datetime", "Select", "Link", "Table", "JSON", "Tab Break", "Section Break", "Column Break"];
const perms = ["read", "write", "create", "delete", "submit", "cancel", "amend", "report", "export", "import", "print", "email", "share"];
const starter = (): Definition => ({ name: "", module: "Custom", autoname: "series:DOC-.####", track_changes: true, fields: [{fieldname:"title", label:"Title",fieldtype:"Data",required:true,in_list_view:true}], permissions: [{role:"System Manager",permlevel:0, ...Object.fromEntries(perms.map(p => [p,true]))}] });
const slug = (value: string) => value.toLowerCase().replace(/[^a-z0-9]+/g,"_").replace(/^_+|_+$/g,"").replace(/^\d/,"f_$&").slice(0,63);

export default function ObjectManager() {
  const dragging = useRef<number|null>(null);
  const [data, setData] = useState<Payload | null>(null);
  const [catalogue, setCatalogue] = useState<CatalogueRow[]>([]);
  const [selected, setSelected] = useState("");
  const [versions, setVersions] = useState<Awaited<ReturnType<typeof api.companyObjectVersions>>>([]);
  const [draft, setDraft] = useState<Definition>(starter);
  const [advanced, setAdvanced] = useState(false);
  const [json, setJson] = useState("");
  const [query, setQuery] = useState("");
  const [app, setApp] = useState("");
  const [module, setModule] = useState("");
  const [kind, setKind] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<{fingerprint:string; changes:Awaited<ReturnType<typeof api.companyObjectPreview>>} | null>(null);
  const current = catalogue.find(x => x.name === selected);
  const revision = data?.objects.find(x => x.name === selected)?.revision;
  useEffect(() => {
    let cancelled = false; setVersions([]);
    if (selected && revision) api.companyObjectVersions(selected).then(v=>{if(!cancelled)setVersions(v);}).catch(e=>{if(!cancelled)setError(errorMessage(e));});
    return () => {cancelled=true;};
  }, [selected,revision]);
  const local = !selected || current?.app === "company";
  const fingerprint = JSON.stringify([selected,draft]);
  const filtered = catalogue.filter(x => (!app || x.app === app) && (!module || x.module === module) && (!kind || (kind === "child" ? x.is_child : kind === "hidden" ? x.hidden : !x.is_child && !x.hidden)) && `${x.name} ${x.module} ${x.app}`.toLowerCase().includes(query.toLowerCase()));
  async function refresh(preferred = "") {
    clearCaches();
    const [result, rows] = await Promise.all([api.companyObjects(), api.documentTypes()]);
    setData(result); setCatalogue(rows); setSelected(preferred);
    setDraft(result.objects.find(x => x.name === preferred)?.definition ?? starter());
    setPreview(null); setAdvanced(false);
  }
  useEffect(() => { refresh().catch(e => setError(errorMessage(e))); }, []);
  function choose(name: string) { setSelected(name); setDraft(data?.objects.find(x => x.name === name)?.definition ?? starter()); setAdvanced(false); setPreview(null); setError(""); setMessage(""); }
  function patch(patch: Partial<Definition>) { setDraft(old => ({...old,...patch})); setPreview(null); }
  function field(i: number, patchValue: Partial<FieldRow>) { patch({fields:draft.fields.map((f,n) => n === i ? {...f,...patchValue} : f)}); }
  function move(i:number, delta:number) { const fields = [...draft.fields]; const j=i+delta; if(j<0||j>=fields.length)return; [fields[i],fields[j]]=[fields[j],fields[i]]; patch({fields}); }
  function moveTo(i:number,j:number) { if(i===j||i<0||j<0||i>=draft.fields.length||j>=draft.fields.length)return; const fields=[...draft.fields];const [item]=fields.splice(i,1);fields.splice(j,0,item);patch({fields}); }
  function permission(i:number, key:string, value:unknown) { patch({permissions:(draft.permissions ?? []).map((p,n) => n === i ? {...p,[key]:value}:p)}); }
  async function validate() { setBusy(true); setError(""); setPreview(null); try { const changes=await api.companyObjectPreview(draft,selected || undefined,revision); setPreview({fingerprint,changes}); } catch(e){setError(errorMessage(e));} finally{setBusy(false);} }
  async function save() { if(preview?.fingerprint!==fingerprint)return; setBusy(true);setError("");setMessage("");try{ const result=selected ? await api.companyObjectUpdate(selected,draft,revision) : await api.companyObjectCreate(draft); const name=result.created||result.updated;await refresh(name);setMessage(`${name} saved. ${result.migration?.length ?? 0} schema operation(s).`);}catch(e){setError(errorMessage(e));}finally{setBusy(false);} }
  async function restore(name:string) {setBusy(true);setError("");try{await api.companyObjectRestore(name);await refresh(name);setMessage(`${name} restored.`);}catch(e){setError(errorMessage(e));}finally{setBusy(false);} }
  async function archive(){if(!selected||!await askConfirm(`Archive ${selected}? Its database records will be retained.`))return;setBusy(true);setError("");try{await api.companyObjectDelete(selected);await refresh();setMessage(`${selected} archived; records retained.`);}catch(e){setError(errorMessage(e));}finally{setBusy(false);} }
  async function restoreVersion(id:string) {
    if(!revision || !selected || !await askConfirm("Restore this historical definition? This replaces the current metadata, not business records. Only cosmetic properties can be restored; permissions, naming, validation and structural changes will be refused.")) return;
    setBusy(true);setError("");try { await api.companyObjectRestoreVersion(selected,id,revision);await refresh(selected);setMessage("Definition version restored."); }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  return <div className="creator document-type-centre">
    <header className="page-head"><div className="titles"><h1>Document Types</h1><span className="muted">Manage DocTypes, fields and form configuration for the active company.</span></div><button className="rbtn primary" disabled={busy} onClick={()=>choose("")}>New DocType</button></header>
    {data && <div className="panel"><strong>Active company:</strong> {data.company} · {catalogue.length} registered document types · {data.objects.length} company-owned</div>}
    {error && <div className="error" role="alert">{error}</div>}{message && <div className="success" role="status">{message}</div>}
    {current && !current.is_child && !current.hidden && <p><a href={`#/app/${encodeURIComponent(current.name)}`}>Open standard list view</a> · Lists and module navigation are generated from the active company metadata and your permissions.</p>}
    {current?.app === "company" && versions.length > 0 && <details className="panel"><summary>Definition version history ({versions.length})</summary>{[...versions].reverse().map(v=><div className="ribbon" key={v.id}><span>{v.saved_on} · {v.saved_by}</span><details><summary>Inspect definition</summary><pre>{JSON.stringify(v.definition,null,2)}</pre></details><button className="rbtn" disabled={busy} onClick={()=>restoreVersion(v.id)}>Restore properties</button></div>)}</details>}
    {data?.conflicts?.length ? <div className="error">{data.conflicts.map(x=><p key={x.name}>{x.name}: {x.reason}</p>)}</div>:null}
    <section className="section"><div className="builder-body"><h3>Document catalogue</h3><div className="creator-opts">
      <label>Search<input aria-label="Search document types" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Name, module or application"/></label>
      <label>Application<select value={app} onChange={e=>{setApp(e.target.value);setModule("");}}><option value="">All applications</option>{[...new Set(catalogue.map(x=>x.app))].sort().map(x=><option key={x}>{x}</option>)}</select></label>
      <label>Module<select value={module} onChange={e=>setModule(e.target.value)}><option value="">All modules</option>{[...new Set(catalogue.filter(x=>!app||x.app===app).map(x=>x.module))].sort().map(x=><option key={x}>{x}</option>)}</select></label>
      <label>Kind<select value={kind} onChange={e=>setKind(e.target.value)}><option value="">All types</option><option value="standard">Standard / submittable</option><option value="child">Child tables</option><option value="hidden">Hidden documents</option></select></label>
      <label>Document type<select aria-label="Select document type" value={selected} disabled={busy} onChange={e=>choose(e.target.value)}><option value="">Create a new company DocType</option>{current&&!filtered.includes(current)&&<option value={current.name}>{current.name}</option>}{filtered.map(x=><option key={x.name} value={x.name}>{x.name} · {x.app}{x.is_child?" · Child":""}</option>)}</select></label>
    </div><p className="muted">{filtered.length} matching types. Installed-app definitions are customized with company-local overlays, never overwritten.</p><a href="#/settings/doctype-creator">Application JSON Creator (developer mode)</a> · <a href="#/settings/developer-studio">Developer Studio</a></div></section>
    {selected && current && !current.is_child && <NamingPreview key={selected} doctype={selected}/>}
    {!local && selected && <CustomizeForm key={selected} initial={selected}/>}
    {local && <section className="section"><div className="builder-body"><h3>{selected?`Edit ${selected}`:"New company DocType"}</h3><p className="muted">Define fields visually. Preview checks the definition before you save it. Existing field types and link targets cannot be changed without a reviewed migration.</p>
      <fieldset disabled={busy} style={{border:0,padding:0,minWidth:0}}><div className="creator-opts">
      <label>Name<input value={draft.name} disabled={!!selected} onChange={e=>patch({name:e.target.value})}/></label><label>Module<input value={draft.module} onChange={e=>patch({module:e.target.value})}/></label>
      <label>Naming rule<input value={String(draft.autoname??"")} onChange={e=>patch({autoname:e.target.value})} placeholder="series:DOC-.####"/></label>
      <label>Title field<select value={String(draft.title_field??"")} onChange={e=>patch({title_field:e.target.value||null})}><option value="">Default</option>{draft.fields.filter(f=>!f.fieldtype.includes("Break")&&f.fieldtype!=="Table").map((f,i)=><option key={i}>{f.fieldname}</option>)}</select></label>
      </div><div className="creator-flags">{([['istable','Child table'],['is_submittable','Submittable'],['track_changes','Track changes'],['hide_from_menu','Hide from menu']] as const).map(([k,l])=><label key={k}><input type="checkbox" checked={!!draft[k]} disabled={!!selected&&['istable','is_submittable'].includes(k)||k==='is_submittable'&&!!draft.istable} onChange={e=>patch({[k]:e.target.checked,...(k==='istable'&&e.target.checked?{is_submittable:false,autoname:'hash'}:{})})}/>{l}</label>)}</div>
      <h4>Fields</h4><div className="table-scroll"><table className="dgrid"><thead><tr><th>Label / field name</th><th>Type</th><th>Options / target</th><th>Required</th><th>List</th><th>Order</th></tr></thead><tbody>{draft.fields.map((f,i)=><tr key={i} onDragOver={e=>{if(dragging.current!==null)e.preventDefault();}} onDrop={e=>{if(dragging.current!==null){e.preventDefault();moveTo(dragging.current,i);dragging.current=null;}}}><td><input aria-label={`Field label ${i+1}`} value={f.label} onChange={e=>field(i,{label:e.target.value,...(!f.fieldname?{fieldname:slug(e.target.value)}:{})})}/><input aria-label={`Field name ${i+1}`} value={f.fieldname} onChange={e=>field(i,{fieldname:e.target.value})}/></td><td><select aria-label={`Field type ${i+1}`} value={f.fieldtype} onChange={e=>field(i,{fieldtype:e.target.value,options:undefined})}>{types.filter(t=>!draft.istable||t!=="Table").map(t=><option key={t}>{t}</option>)}</select></td><td>{f.fieldtype==='Select'?<textarea aria-label={`Choices ${i+1}`} value={Array.isArray(f.options)?f.options.join('\n'):f.options??''} onChange={e=>field(i,{options:e.target.value})}/>:['Link','Table'].includes(f.fieldtype)?<select aria-label={`Target ${i+1}`} value={String(f.options??'')} onChange={e=>field(i,{options:e.target.value})}><option value="">Choose target</option>{catalogue.filter(x=>f.fieldtype==='Table'?x.is_child:!x.is_child).map(x=><option key={x.name}>{x.name}</option>)}</select>:null}</td><td><input type="checkbox" aria-label={`Required ${i+1}`} checked={!!f.required} onChange={e=>field(i,{required:e.target.checked})}/></td><td><input type="checkbox" aria-label={`In list ${i+1}`} checked={!!f.in_list_view} onChange={e=>field(i,{in_list_view:e.target.checked})}/></td><td><span draggable={!busy} role="img" aria-label="Drag field to reorder" title="Drag field to reorder; or use arrows" onDragStart={e=>{dragging.current=i;e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("text/plain",String(i));}} onDragEnd={()=>{dragging.current=null;}} style={{cursor:"grab",padding:4}}>⠿</span><button type="button" className="rbtn" disabled={!i} onClick={()=>move(i,-1)}>↑</button><button type="button" className="rbtn" disabled={i===draft.fields.length-1} onClick={()=>move(i,1)}>↓</button><button type="button" className="rbtn" onClick={()=>patch({fields:draft.fields.filter((_,n)=>i!==n)})}>Remove</button></td></tr>)}</tbody></table></div>
      <button className="rbtn" onClick={()=>patch({fields:[...draft.fields,{label:"",fieldname:"",fieldtype:"Data"}]})}>Add field</button>
      <details><summary>Advanced field properties</summary>{draft.fields.map((f,i)=><div key={i} className="admin-card"><strong>{f.label||f.fieldname||`Field ${i+1}`}</strong><div className="creator-opts">{['description','depends_on','mandatory_depends_on','read_only_depends_on','fetch_from'].map(k=><label key={k}>{k.replaceAll('_',' ')}<input value={String(f[k]??'')} onChange={e=>field(i,{[k]:e.target.value})}/></label>)}<label>Default (JSON value)<input key={`${selected}-${i}-${f.fieldname}`} defaultValue={f.default===undefined?'':JSON.stringify(f.default)} onBlur={e=>{try{field(i,{default:e.target.value===''?undefined:JSON.parse(e.target.value)});setError("");}catch{setError('Default must be valid JSON, e.g. 0, false or "text".');e.target.value=f.default===undefined?'':JSON.stringify(f.default);}}}/></label>{['hidden','read_only','unique','in_standard_filter'].map(k=><label key={k}><input type="checkbox" checked={!!f[k]} onChange={e=>field(i,{[k]:e.target.checked})}/>{k.replaceAll('_',' ')}</label>)}</div></div>)}</details>
      {!draft.istable&&<details><summary>Role permissions</summary><div className="table-scroll"><table className="dgrid"><thead><tr><th>Role</th><th>Level</th>{perms.map(k=><th key={k}>{k}</th>)}<th/></tr></thead><tbody>{(draft.permissions??[]).map((p,i)=><tr key={i}><td><input value={String(p.role??'')} onChange={e=>permission(i,'role',e.target.value)}/></td><td><input type="number" min={0} value={Number(p.permlevel??0)} onChange={e=>permission(i,'permlevel',Number(e.target.value))}/></td>{perms.map(k=><td key={k}><input type="checkbox" checked={!!p[k]} onChange={e=>permission(i,k,e.target.checked)}/></td>)}<td><button className="rbtn" onClick={()=>patch({permissions:(draft.permissions??[]).filter((_,n)=>n!==i)})}>Remove</button></td></tr>)}</tbody></table></div><button className="rbtn" onClick={()=>patch({permissions:[...(draft.permissions??[]),{role:'',permlevel:0}]})}>Add role</button></details>}
      <button className="rbtn" onClick={()=>{setAdvanced(!advanced);setJson(JSON.stringify(draft,null,2));}}>Advanced JSON</button>{advanced&&<><textarea className="code-editor" rows={16} value={json} onChange={e=>setJson(e.target.value)}/><button className="rbtn" onClick={()=>{try{const next=JSON.parse(json);if(!next||!Array.isArray(next.fields)||typeof next.name!=='string')throw Error('A definition needs a name and fields array');setDraft(next);setPreview(null);setAdvanced(false);setError('');}catch(e){setError(errorMessage(e));}}}>Apply JSON to editor</button></>}
      </fieldset><div className="actions"><button className="rbtn" disabled={busy||advanced} onClick={validate}>Preview changes</button><button className="rbtn primary" disabled={busy||advanced||preview?.fingerprint!==fingerprint} onClick={save}>{selected?'Save changes':'Create DocType'}</button>{selected&&<><button className="rbtn danger" disabled={busy} onClick={archive}>Archive DocType</button>{!current?.is_child&&<><a href={`#/app/${encodeURIComponent(selected)}`}>Open records</a><a href={`#/settings/layout/${encodeURIComponent(selected)}`}>Design form</a></>}</>}</div>{preview&&<div className="intro" role="status">Validated {preview.changes.name}. Added: {preview.changes.added_fields.join(', ')||'none'}; changed: {preview.changes.changed_fields.join(', ')||'none'}; removed (values retained): {preview.changes.removed_fields.join(', ')||'none'}.</div>}
    </div></section>}
    {selected&&<details className="section"><summary>Client & server scripts — {selected}</summary><ScriptManager key={selected} initialDoctype={selected}/></details>}
    <details className="section"><summary>Archived DocTypes ({data?.archived.length??0})</summary>{data?.archived.map((x,i)=><div key={i}>{x.definition?.name} · {x.deleted_on}<button className="rbtn" disabled={busy||!x.definition} onClick={()=>x.definition&&restore(x.definition.name)}>Restore</button></div>)}</details>
  </div>;
}

function NamingPreview({doctype}:{doctype:string}) {
  const [on,setOn]=useState("");const [value,setValue]=useState<Awaited<ReturnType<typeof api.namingPreview>>|null>(null);const [error,setError]=useState("");const [busy,setBusy]=useState(false);const [pattern,setPattern]=useState("");
  async function refresh(){setBusy(true);setError("");setValue(null);try{const next=await api.namingPreview(doctype,on||undefined);setValue(next);setPattern(next.override??"");}catch(e){setError(errorMessage(e));}finally{setBusy(false);}}
  async function save(reset=false){if(!await askConfirm(reset?"Restore definition numbering? Existing counters and document names will be preserved.":"Change numbering for future documents? Existing names and counters will be preserved."))return;setBusy(true);setError("");try{await api.setNamingOverride(doctype,reset?null:pattern.trim());await refresh();}catch(e){setError(errorMessage(e));}finally{setBusy(false);}}
  return <details className="section"><summary>Naming series — {doctype}</summary><div className="builder-body"><label>Transaction date (optional)<input type="date" value={on} onChange={e=>{setOn(e.target.value);setValue(null);}}/></label><button type="button" className="rbtn" disabled={busy} onClick={refresh}>Preview next name</button>{error&&<p role="alert">{error}</p>}{value&&<><p>Definition: {value.definition_rule} · Effective: {value.effective_rule}</p><p>{value.example?`Estimated next name: ${value.example} (counter ${value.current_counter})`:'No series estimate available for this naming rule.'} · {value.date}</p><p className="muted">Read-only estimate, not a number reservation. No counter is advanced.</p>{value.standalone_rule_available&&<><label>Company naming pattern<input value={pattern} onChange={e=>setPattern(e.target.value)} placeholder="PAY-.YYYY.-.#####"/></label><div className="toolbar"><button type="button" className="rbtn" disabled={busy||!pattern.trim()} onClick={()=>save()}>Save pattern</button><button type="button" className="rbtn" disabled={busy} onClick={()=>save(true)}>Restore definition rule</button></div><p className="muted">Standalone configuration. Review and transfer naming rules before installing ERP; ERP naming rules take precedence once installed.</p></>}{value.rule_document_available&&<><a href={`#/app/Naming%20Series%20Rule${value.rule_document_exists?`/${encodeURIComponent(doctype)}`:''}`}>{value.rule_document_exists?'Edit existing ERP Naming Series Rule':'Open ERP Naming Series Rules to create a rule'}</a>{value.standalone_rule&&<p role="alert">Previous standalone pattern: {value.standalone_rule}. Review it before issuing new documents under ERP numbering.</p>}</>}</>}</div></details>;
}
