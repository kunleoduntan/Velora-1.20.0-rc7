import { shortcutLink } from "../shortcutNavigation";
import {useEffect,useRef,useState} from "react";
import {api,errorMessage,lookupContext,withTimeout,type ReportResultData} from "../api";
import {defaultExecutiveReports,permittedSelection,executiveFilters,previousPeriod,validPeriod,canCompare,comparableSummary,numericValue,executiveSummary,executiveLayout,moveWidget,dropWidget,targetProgress,maxWidgets,executivePresets,widgetHeightOptions,refreshDelay,type Period} from "../executiveIntelligence";
import {visualHash,type VisualModule} from "../visualisation";
import VisualReportChart from "./VisualReportChart";
import VisualDirectory from "./VisualDirectory";
import LinkField from "./LinkField";
import type {SchoolDashboardScope} from "../executiveIntelligence";
import {formatReportValue} from "../format";

type Entry={state:"loading"}|{state:"unavailable";message:string}|{state:"ready";result:ReportResultData;previous:ReportResultData|null;scope:string;comparison:string;filters:Record<string,unknown>};
const today=()=>new Date().toISOString().slice(0,10);
const first=()=>today().slice(0,8)+"01";
function value(v:unknown,ft?:string,report?:string){const n=numericValue(v);if(ft==="Percent"&&n!==null)return report==="Headcount Analysis"?`${n.toLocaleString()}%`:`${n.toLocaleString()} (report value)`;return n===0?"0":formatReportValue(v,ft||"Data")||"Not available";}
function PersonalTarget({result}:{result:ReportResultData}){
 const metrics=executiveSummary(result).filter(s=>["Currency","Int","Float"].includes(s.fieldtype||"")&&numericValue(s.value)!==null&&numericValue(s.value)!>=0).filter((s,_,all)=>all.filter(x=>x.label===s.label).length===1);
 const [label,setLabel]=useState("");const [target,setTarget]=useState("");
 const metric=metrics.find(s=>s.label===label);const progress=metric?targetProgress(metric.value,target):null;
 if(!metrics.length)return null;
 return <details><summary>Personal target comparison</summary><p className="muted">Optional what-if target for the selected native metric and report scope. Not a configured budget, approval, or performance rating.</p><div className="executive-controls"><label>Metric<select value={label} onChange={e=>{setLabel(e.target.value);setTarget("");}}><option value="">Select metric</option>{metrics.map(s=><option key={s.label} value={s.label}>{s.label} ({s.fieldtype==="Currency"?result.currency||"report currency":s.fieldtype})</option>)}</select></label>{metric&&<label>Positive target (same units)<input type="number" min="0" step="any" value={target} onChange={e=>setTarget(e.target.value)}/></label>}</div>{progress&&<div className="viz-target"><svg viewBox="0 0 120 74" role="img" aria-label={`${progress.percent.toFixed(1)} percent of personal target`}><path d="M10 65 A50 50 0 0 1 110 65" fill="none" stroke="var(--line)" strokeWidth="10"/><path d="M10 65 A50 50 0 0 1 110 65" fill="none" stroke="var(--brand,#3867d6)" strokeWidth="10" pathLength="100" strokeDasharray={`${progress.arc} 100`}/><text x="60" y="58" textAnchor="middle" fontSize="17" fill="currentColor">{progress.percent.toFixed(1)}%</text></svg><span>Actual / personal target: {value(metric!.value,metric!.fieldtype,result.report_name)} / {value(Number(target),metric!.fieldtype,result.report_name)}</span></div>}</details>;
}
export default function ExecutiveIntelligence({module}:{module:VisualModule}){
 const dragging=useRef<string|null>(null);
 const [chosen,setChosen]=useState(()=>defaultExecutiveReports(module));
 const [widths,setWidths]=useState<Record<string,number>>({});
 const [heights,setHeights]=useState<Record<string,number>>({});
 const [refresh,setRefresh]=useState(0);
 const [visible,setVisible]=useState(()=>!document.hidden);
 const presets=executivePresets(module);
 const [layoutMessage,setLayoutMessage]=useState("");
 const [syncing,setSyncing]=useState(false);
 const [canPublish,setCanPublish]=useState(false);
 const [period,setPeriod]=useState<Period>(()=>({from:first(),to:today()}));
 const [compare,setCompare]=useState(false);
 const [schoolScope,setSchoolScope]=useState<SchoolDashboardScope>({school:""});
 const isSchool=module.id==="schoolone";
 const [running,setRunning]=useState(false);
 const [runScope,setRunScope]=useState("");
 const [entries,setEntries]=useState<Record<string,Entry>>({});
 const sequence=useRef(0);
 const pending=useRef<AbortController|null>(null);
 const context=lookupContext();
 const names=permittedSelection(module,chosen);
 const catalogue=JSON.stringify(module.reports.map(r=>r.name));
 const signature=JSON.stringify([context,module.id,catalogue,names,period,compare,isSchool?schoolScope:null]);
 useEffect(()=>{const update=()=>setVisible(!document.hidden);document.addEventListener("visibilitychange",update);return()=>document.removeEventListener("visibilitychange",update);},[]);
 useEffect(()=>{++sequence.current;setEntries({});setRunning(false);setRunScope("");return()=>{++sequence.current;pending.current?.abort();pending.current=null;};},[signature]);
 useEffect(()=>{let active=true;setCanPublish(false);api.companyVisualLayout(module.id).then(x=>{if(active&&context===lookupContext())setCanPublish(x.can_publish);}).catch(()=>{});return()=>{active=false;};},[context,module.id]);
 async function sharedLayout(publish:boolean){
  const scope=lookupContext();setSyncing(true);setLayoutMessage("");
  try{const response=publish?await api.publishCompanyVisualLayout(module.id,executiveLayout(module,{order:names,widths,heights})):await api.companyVisualLayout(module.id);
   if(scope!==lookupContext())return;setCanPublish(response.can_publish);
   if(publish){setLayoutMessage("Company dashboard published. Personal layouts were not changed.");return;}
   if(response.layout===null){setLayoutMessage("No company dashboard published for this module.");return;}
   const layout=executiveLayout(module,response.layout);setChosen(layout.order);setWidths(layout.widths);setHeights(layout.heights||{});setLayoutMessage("Company dashboard loaded with your current report permissions.");
  }catch(e){if(scope===lookupContext())setLayoutMessage(errorMessage(e));}finally{setSyncing(false);}
 }
 async function syncLayout(save:boolean){
  const scope=lookupContext();const key=`visualisation-layout:v1:${module.id}`;
  setSyncing(true);setLayoutMessage("");
  try{if(save){const layout=executiveLayout(module,{order:names,widths,heights});await api.saveReportLayout(key,layout);if(scope===lookupContext())setLayoutMessage("Dashboard layout saved to your company account.");}
  else{const stored=await api.getReportLayout(key);if(scope!==lookupContext())return;if(stored){const layout=executiveLayout(module,stored);setChosen(layout.order);setWidths(layout.widths);setHeights(layout.heights||{});setLayoutMessage("Saved dashboard loaded.");}else setLayoutMessage("No saved dashboard for this module.");}}
  catch(e){if(scope===lookupContext())setLayoutMessage(errorMessage(e));}finally{setSyncing(false);}
 }
 async function run(){
  if(!validPeriod(period)||!names.length||running||(isSchool&&!schoolScope.school))return;
  pending.current?.abort();const controller=new AbortController();pending.current=controller;
  const id=++sequence.current,scope=context;
  const live=()=>id===sequence.current&&scope===lookupContext()&&!controller.signal.aborted;
  const save=(name:string,entry:Entry)=>{if(live())setEntries(old=>({...old,[name]:entry}));};
  setRunning(true);setRunScope(signature);setEntries(Object.fromEntries(names.map(n=>[n,{state:"loading" as const}])));
  try{for(const name of names){
    if(!live())return;
    try{
      const def=await withTimeout(signal=>api.reportDef(name,signal),controller.signal,30000);if(!live())return;
      const plan=def.name===name?executiveFilters(def,period,isSchool?schoolScope:undefined):null;
      if(!plan){save(name,{state:"unavailable",message:isSchool?"Selected scope is not supported by this report. Clear incompatible dimensions or open the native report.":"Open the native report to supply its required filters."});continue;}
      const result=await withTimeout(signal=>api.runReport(name,plan.filters,signal),controller.signal,90000);if(!live())return;
      if(result.report_name!==name)throw Error("Unexpected report result");
      let previous:ReportResultData|null=null,comparison="";
      if(compare){const prev=plan.periodApplied&&canCompare(name)?previousPeriod(period):null;
       if(prev){try{const prior=await withTimeout(signal=>api.runReport(name,{...plan.filters,from_date:prev.from,to_date:prev.to},signal),controller.signal,90000);if(!live())return;
        if(prior.report_name!==name||prior.company!==result.company||prior.currency!==result.currency)throw Error("Incompatible comparison scope");
        previous=prior;comparison=`Previous period: ${prev.from} to ${prev.to}`;
       }catch{comparison="Previous period unavailable";}}
       else comparison="Prior-period comparison not configured for this report";
      }
      save(name,{state:"ready",result,previous,scope:plan.periodApplied?`${period.from} to ${period.to} (native report semantics)`:plan.filters.as_of?`As of ${plan.filters.as_of}`:isSchool?"Selected school dimensions; dates not applied to this report":"Native report defaults; not controlled by dashboard dates",comparison,filters:plan.filters});
    }catch(e){save(name,{state:"unavailable",message:errorMessage(e)});}
  }}finally{if(pending.current===controller)pending.current=null;if(live())setRunning(false);}
 }
 // Opt-in foreground refresh, after a successful manual start. Never overlap a running batch.
 useEffect(()=>{const delay=refreshDelay(refresh,visible,running,runScope===signature&&!!runScope&&Object.values(entries).some(e=>e.state==="ready"));
  if(delay===null)return;
  const timer=window.setTimeout(()=>{if(!document.hidden&&context===lookupContext())void run();},delay);
  return()=>window.clearTimeout(timer);
 },[refresh,visible,running,runScope,signature,entries]);
 if(!module.reports.length)return null;
 return <section className="panel executive-intelligence" aria-label={`${module.title} executive analysis`}>
  <header><div><h2>Executive analysis</h2><p className="muted">Choose up to {maxWidgets} authorised reports. Figures, currencies, filters and notes come from the native report runner; no new accounting calculations.</p></div></header>
  {isSchool&&<div className="executive-controls" aria-label="School dashboard scope"><label>School (required)<LinkField doctype="School" ariaLabel="Dashboard school" value={schoolScope.school} onChange={school=>setSchoolScope({school})}/></label>
    {schoolScope.school&&<><label>Academic session<LinkField doctype="Academic Session" ariaLabel="Dashboard session" filters={[["school","=",schoolScope.school]]} value={schoolScope.academic_session||""} onChange={academic_session=>setSchoolScope(s=>({...s,academic_session,academic_term:undefined,school_class:undefined}))}/></label>
    <label>Academic term<LinkField doctype="Academic Term" ariaLabel="Dashboard term" filters={[["school","=",schoolScope.school],...(schoolScope.academic_session?[["academic_session","=",schoolScope.academic_session] as [string,string,unknown]]:[])]} value={schoolScope.academic_term||""} onChange={academic_term=>setSchoolScope(s=>({...s,academic_term,school_class:undefined}))}/></label>
    <label>Campus<LinkField doctype="Campus" ariaLabel="Dashboard campus" filters={[["school","=",schoolScope.school]]} value={schoolScope.campus||""} onChange={campus=>setSchoolScope(s=>({...s,campus,school_class:undefined}))}/></label>
    <label>Class<LinkField doctype="Class" ariaLabel="Dashboard class" filters={[["school","=",schoolScope.school],...(schoolScope.campus?[["campus","=",schoolScope.campus] as [string,string,unknown]]:[]),...(schoolScope.academic_session?[["academic_session","=",schoolScope.academic_session] as [string,string,unknown]]:[])]} value={schoolScope.school_class||""} onChange={school_class=>setSchoolScope(s=>({...s,school_class}))}/></label>
    <button className="rbtn" type="button" onClick={()=>setSchoolScope({school:schoolScope.school})}>Clear optional dimensions</button></>}
    <p className="muted">Choose a school before running. A selected optional dimension must be supported by a report; unsupported reports are not run. Register overview above remains company-wide.</p></div>}
  <div className="executive-controls"><label>From (UTC)<input type="date" value={period.from} onChange={e=>setPeriod(p=>({...p,from:e.target.value}))}/></label><label>To (UTC)<input type="date" value={period.to} onChange={e=>setPeriod(p=>({...p,to:e.target.value}))}/></label><label className="executive-compare"><input type="checkbox" checked={compare} onChange={e=>setCompare(e.target.checked)}/> Compare prior period where supported</label><button type="button" className="rbtn primary" disabled={running||!validPeriod(period)||!names.length||(isSchool&&!schoolScope.school)} onClick={()=>void run()}>{running?"Running…":"Run dashboard"}</button></div>
  {!validPeriod(period)&&<p className="error" role="alert">Choose a valid date range of at most 366 days.</p>}
  {!!presets.length&&<div className="executive-presets"><strong>Ready-to-use dashboards</strong>{presets.map(p=><button type="button" className="rbtn" key={p.label} onClick={()=>{setChosen(p.order);setWidths({});setHeights({});}}>{p.label} ({p.order.length})</button>)}</div>}
  <div className="executive-controls"><label>Foreground refresh<select value={refresh} onChange={e=>setRefresh(Number(e.target.value))}><option value={0}>Off</option><option value={5}>Every 5 minutes</option><option value={15}>Every 15 minutes</option></select></label><small className="muted">Starts after Run dashboard; pauses in hidden tabs. Not a scheduled server job.</small></div>
  <details><summary>Pick analytical widgets ({names.length}/{maxWidgets})</summary><VisualDirectory items={module.reports} label="dashboard widgets" grid="executive-picker" render={r=><label key={r.name}><input type="checkbox" checked={names.includes(r.name)} disabled={!names.includes(r.name)&&names.length>=maxWidgets} onChange={e=>setChosen(e.target.checked?[...names,r.name]:names.filter(n=>n!==r.name))}/>{r.name}</label>}/><button className="rbtn" type="button" onClick={()=>{setChosen(defaultExecutiveReports(module));setWidths({});setHeights({});}}>Restore defaults</button></details>
  <details><summary>Arrange and save dashboard</summary><div className="executive-layout-editor">{names.map((name,i)=><div key={name} onDragOver={e=>{if(dragging.current)e.preventDefault();}} onDrop={e=>{e.preventDefault();if(dragging.current)setChosen(dropWidget(names,dragging.current,name));dragging.current=null;}}><span draggable className="executive-drag" title="Drag to reorder" onDragStart={e=>{dragging.current=name;e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("text/plain",name);}} onDragEnd={()=>{dragging.current=null;}}>⋮⋮</span><strong>{name}</strong><button type="button" className="rbtn" disabled={i===0} onClick={()=>setChosen(moveWidget(names,name,-1))} aria-label={`Move ${name} earlier`}>↑</button><button type="button" className="rbtn" disabled={i===names.length-1} onClick={()=>setChosen(moveWidget(names,name,1))} aria-label={`Move ${name} later`}>↓</button><label>Width <select value={widths[name]||1} onChange={e=>setWidths(old=>({...old,[name]:Number(e.target.value)}))}><option value={1}>Normal</option><option value={2}>Full</option></select></label><label>Height <select value={heights[name]||0} onChange={e=>setHeights(old=>({...old,[name]:Number(e.target.value)}))}>{widgetHeightOptions.map(h=><option key={h} value={h}>{h?`${h} px`:"Auto"}</option>)}</select></label></div>)}</div><button type="button" className="rbtn" disabled={syncing} onClick={()=>void syncLayout(true)}>Save account dashboard</button> <button type="button" className="rbtn" disabled={syncing} onClick={()=>void syncLayout(false)}>Load account dashboard</button> <button type="button" className="rbtn" disabled={syncing} onClick={()=>void sharedLayout(false)}>Load company dashboard</button>{canPublish&&<button type="button" className="rbtn" disabled={syncing} onClick={()=>{if(window.confirm("Publish this report arrangement to the company? Existing personal dashboards remain unchanged."))void sharedLayout(true);}}>Publish company dashboard</button>}{layoutMessage&&<p role="status">{layoutMessage}</p>}</details>
  {!names.length&&<p className="muted">Select a report to build your analytical overview.</p>}
  {!!names.length&&runScope!==signature&&<p className="muted">Run dashboard to load the current authorised results. Reports with independent date rules keep their native filters.</p>}
  {runScope===signature&&<div className="executive-grid">{names.map(name=>{const entry=entries[name];const query=entry?.state==="ready"?new URLSearchParams(Object.entries(entry.filters).map(([k,v])=>[k,String(v)])):null;const href=visualHash(module.id,name)+(query&&query.size?`&${query}`:"");return <article className={`executive-tile${widths[name]===2?" executive-tile-wide":""}`} key={name} style={heights[name]?{maxHeight:heights[name],overflow:"auto"}:undefined}><h3>{name}</h3><a {...shortcutLink(href)}>Open native report ↗</a>{!entry||entry.state==="loading"?<p role="status">Loading…</p>:entry.state==="unavailable"?<p className="muted" role="status">{entry.message}</p>:<><p className="muted">{entry.scope} · {entry.result.currency||"Report units"} · {entry.result.generated_at}</p>{entry.result.filters.length>0&&<p className="muted">{entry.result.filters.map(([k,v])=>`${k}: ${v}`).join(" · ")}</p>}{entry.comparison&&<p className="muted">{entry.comparison}</p>}<div className="executive-kpis">{executiveSummary(entry.result).map((s,i)=>{const prior=comparableSummary(entry.result,entry.previous).find(x=>x.label===s.label);return <div key={i}><small>{s.label}</small><strong>{value(s.value,s.fieldtype,name)}</strong>{prior&&<small>Previous: {value(prior.previous,prior.fieldtype,name)}</small>}</div>})}</div><VisualReportChart name={name} result={entry.result}/><PersonalTarget key={`${signature}:${entry.result.generated_at}`} result={entry.result}/>{!executiveSummary(entry.result).length&&<p className="muted">No published summary metrics; open the report for authoritative totals and detailed rows.</p>}{entry.result.notes.length>0&&<details open><summary>Report basis and limitations</summary><ul>{entry.result.notes.map((n,i)=><li key={i}>{n}</li>)}</ul></details>}</>}</article>})}</div>}
 </section>;
}
