import { useEffect, useMemo, useRef, useState } from "react";
import { api, errorMessage, getCompany, userKey, type ReportResultData } from "../api";
import { openInNewTab } from "../router";
import { formatReportValue } from "../format";
import { blankColumns, defaultLayout, foldedRows, frozenOffsets, moveColumn, normalizeLayout, orderedColumns, visibleColumns, reportColumnWidth } from "../reportLayout";
const NUMERIC = ["Currency", "Float", "Int", "Percent"];
const MIN_WIDTH = 64, MAX_WIDTH = 640;

/** Shared presentation layer. Report values and totals remain authoritative on the server. */
export default function ReportSheet(props: { result: ReportResultData; loading?: boolean; onVisibleColumns?: (columns: string[]) => void; layoutId?: string }) {
  const {result} = props;
  const key = `velora.report.layout.v1.${JSON.stringify([userKey(),getCompany(),props.layoutId || result.report_name || result.title])}`;
  return <Sheet key={key} {...props} storageKey={key} reportKey={props.layoutId || result.report_name || result.title}/>;
}
function Sheet({result,loading,onVisibleColumns,storageKey,reportKey}: {result: ReportResultData; loading?: boolean; onVisibleColumns?: (columns: string[])=>void; storageKey:string;reportKey:string}) {
  const [layout,setLayout] = useState(()=>{try{return normalizeLayout(JSON.parse(localStorage.getItem(storageKey)||"null"));}catch{return defaultLayout();}});
  const [syncing,setSyncing]=useState(false); const [syncMessage,setSyncMessage]=useState("");
  // Explicit cross-device sync avoids overwriting a more recent local layout on mount.
  async function sync(save:boolean){setSyncing(true);setSyncMessage("");try{if(save){await api.saveReportLayout(reportKey,layout);setSyncMessage("Layout saved to your company account.");}else{const stored=await api.getReportLayout(reportKey);if(stored){setLayout(normalizeLayout(stored));setSyncMessage("Saved layout loaded.");}else setSyncMessage("No account layout saved yet.");}}catch(e){setSyncMessage(errorMessage(e));}finally{setSyncing(false);}}
  const [query,setQuery]=useState(""); const [picker,setPicker]=useState(false); const [columnQuery,setColumnQuery]=useState("");
  const [collapsed,setCollapsed]=useState<Set<number>>(new Set());
  const [full,setFull]=useState(false);
  const drag=useRef<string|null>(null); const resizeCleanup=useRef<(()=>void)|null>(null);
  useEffect(()=>{try{localStorage.setItem(storageKey,JSON.stringify(layout));}catch{/* optional preference storage */}},[storageKey,layout]);
  useEffect(()=>()=>resizeCleanup.current?.(),[]);
  useEffect(()=>{setCollapsed(new Set());},[result]);
  useEffect(()=>{if(!full)return;const close=(e:KeyboardEvent)=>{if(e.key==="Escape")setFull(false);};window.addEventListener("keydown",close);return()=>window.removeEventListener("keydown",close);},[full]);
  const blanks=useMemo(()=>blankColumns(result),[result]);
  const ordered=useMemo(()=>orderedColumns(result.columns,layout.order),[result.columns,layout.order]);
  const cols=useMemo(()=>visibleColumns(result,layout,blanks),[result,layout,blanks]);
  const visible=useMemo(()=>new Set(cols.map(c=>c.fieldname)),[cols]);
  const visibleKey=JSON.stringify(cols.map(c=>c.fieldname));
  useEffect(()=>{onVisibleColumns?.(JSON.parse(visibleKey));},[visibleKey,onVisibleColumns]);
  const first=result.columns[0]?.fieldname;
  const q=query.trim().toLowerCase();
  const indices=useMemo(()=>q?result.rows.flatMap((r,i)=>r.type==="data" && result.columns.some(c=>formatReportValue(r.values[c.fieldname],c.fieldtype).toLowerCase().includes(q))?[i]:[]):foldedRows(result.rows,collapsed),[result,q,collapsed]);
  const autoWidths=useMemo(()=>Object.fromEntries(result.columns.map(c=>[c.fieldname,reportColumnWidth(result,c,formatReportValue,MIN_WIDTH,MAX_WIDTH)])),[result]);
  const widthOf=(field:string)=>layout.widths[field]||autoWidths[field]||MIN_WIDTH;
  const offsets=frozenOffsets(cols.map(c=>c.fieldname),layout.freezeCount,widthOf);
  const sticky=(field:string):React.CSSProperties=>Object.hasOwn(offsets,field)?{position:"sticky",left:offsets[field]}:{};
  function beginResize(event:React.PointerEvent<HTMLSpanElement>,field:string){
    event.preventDefault();event.stopPropagation();resizeCleanup.current?.();
    const start=event.clientX,w=event.currentTarget.parentElement?.getBoundingClientRect().width||widthOf(field);
    const move=(e:PointerEvent)=>setLayout(old=>({...old,widths:{...old.widths,[field]:Math.round(Math.max(MIN_WIDTH,Math.min(MAX_WIDTH,w+e.clientX-start)))}}));
    const end=()=>{window.removeEventListener("pointermove",move);window.removeEventListener("pointerup",end);window.removeEventListener("pointercancel",end);resizeCleanup.current=null;};
    resizeCleanup.current=end;window.addEventListener("pointermove",move);window.addEventListener("pointerup",end);window.addEventListener("pointercancel",end);
  }
  function move(from:string,to:string){setLayout(old=>({...old,order:moveColumn(result.columns,old.order,from,to)}));}
  const grouped=result.rows.some((r,i)=>r.type==="header" && (result.rows[i+1]?.indent??0)>r.indent);
  return <div className={`report-sheet compact-report${full?" report-fullscreen":""}`} aria-busy={loading}>
    <div className="report-head">{result.company&&<div className="rh-company">{result.company}</div>}<h2>{result.title}</h2>{(result.subtitle||result.currency)&&<div className="muted">{result.subtitle}{result.currency?` | Amounts in ${result.currency}`:""}</div>}{result.filters.length>0&&<div className="muted"><em>Filters: {result.filters.map(([k,v])=>v!==""?`${k} = ${v}`:k).join("; ")}</em></div>}</div>
    {result.summary.length>0&&<div className="summary-cards">{result.summary.map(s=><div className="summary-card" key={s.label}><small>{s.label}</small><strong>{formatReportValue(s.value,s.fieldtype??"Data")}</strong></div>)}</div>}
    <div className="report-grid-tools">
      <button type="button" className="rbtn" aria-expanded={picker} onClick={()=>setPicker(x=>!x)}>Pick Columns ({cols.length}/{result.columns.length})</button>
      <button type="button" className="rbtn" onClick={()=>setFull(x=>!x)}>{full?"Exit full screen":"Full screen"}</button>
      {grouped&&<><button type="button" className="rbtn" disabled={!!q} onClick={()=>setCollapsed(new Set(result.rows.flatMap((r,i)=>r.type==="header"?[i]:[])))}>Collapse groups</button><button type="button" className="rbtn" onClick={()=>setCollapsed(new Set())}>Expand groups</button></>}
      {result.rows.length>0&&<div className="report-search"><input type="search" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search rows…" aria-label="Search report rows"/>{q&&<small className="muted">{indices.length} matching data rows; totals not recalculated</small>}</div>}
    </div>
    {picker&&<div className="report-column-picker"><div className="report-grid-tools"><input aria-label="Find columns" placeholder="Find columns…" value={columnQuery} onChange={e=>setColumnQuery(e.target.value)}/><button type="button" className="rbtn" onClick={()=>setLayout(old=>({...old,visibility:Object.fromEntries(result.columns.map(c=>[c.fieldname,true]))}))}>Select all</button><button type="button" className="rbtn" onClick={()=>setLayout(defaultLayout())}>Reset to default</button><button type="button" className="rbtn" onClick={()=>setPicker(false)}>Done</button></div>
      <div className="report-grid-tools"><label><input type="checkbox" checked={layout.hideBlank} onChange={e=>setLayout(old=>({...old,hideBlank:e.target.checked}))}/> Hide blank columns by default</label><label>Freeze leading columns <select value={layout.freezeCount} onChange={e=>setLayout(old=>({...old,freezeCount:Number(e.target.value),freezeFirst:Number(e.target.value)>0}))}>{Array.from({length:9},(_,i)=><option key={i} value={i}>{i}</option>)}</select></label><button type="button" className="rbtn" disabled={syncing} onClick={()=>sync(true)}>Save layout to account</button><button type="button" className="rbtn" disabled={syncing} onClick={()=>sync(false)}>Load account layout</button>{syncMessage&&<small role="status">{syncMessage}</small>}</div>
      <div className="report-column-options">{ordered.map((c,i)=>!c.label.toLowerCase().includes(columnQuery.trim().toLowerCase())?null:<div key={c.fieldname} className="report-column-option" draggable={i>0} onDragStart={()=>{drag.current=c.fieldname;}} onDragEnd={()=>{drag.current=null;}} onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(drag.current)move(drag.current,c.fieldname);drag.current=null;}}><label><input type="checkbox" disabled={i===0} checked={visible.has(c.fieldname)} onChange={e=>setLayout(old=>({...old,visibility:{...old.visibility,[c.fieldname]:e.target.checked}}))}/>{c.label}{i===0?" (required)":blanks.has(c.fieldname)?" (blank)":""}</label><button type="button" className="rbtn" aria-label={`Move ${c.label} up`} disabled={i<2} onClick={()=>move(c.fieldname,ordered[i-1].fieldname)}>↑</button><button type="button" className="rbtn" aria-label={`Move ${c.label} down`} disabled={i===0||i===ordered.length-1} onClick={()=>move(c.fieldname,ordered[i+1].fieldname)}>↓</button></div>)}</div>
    </div>}
    {result.rows.length===0?<p className="muted" data-testid="report-empty">No data for these filters.</p>:<div className="report-grid-scroll"><table className="report report-resizable" style={{width:cols.reduce((s,c)=>s+widthOf(c.fieldname),0)}}><colgroup>{cols.map(c=><col key={c.fieldname} style={{width:widthOf(c.fieldname)}}/>)}</colgroup><thead><tr>{cols.map(c=><th key={c.fieldname} className={`${NUMERIC.includes(c.fieldtype)?"num":""}${Object.hasOwn(offsets,c.fieldname)?" report-frozen":""}`} style={{width:widthOf(c.fieldname),minWidth:MIN_WIDTH,...sticky(c.fieldname)}}><span className="report-heading-label" title={c.label}>{c.label}</span><span className="report-col-resize" role="separator" aria-orientation="vertical" aria-label={`Resize ${c.label} column`} onPointerDown={e=>beginResize(e,c.fieldname)}/></th>)}</tr></thead><tbody>{indices.map(i=>{const r=result.rows[i];return <tr key={i} className={`rp-${r.type}`} data-row-type={r.type}>{cols.map(c=>{const value=r.type==="header"&&c.fieldname!==first?"":formatReportValue(r.values[c.fieldname],c.fieldtype);return <td key={c.fieldname} title={value} className={`${NUMERIC.includes(c.fieldtype)?"num":""}${Object.hasOwn(offsets,c.fieldname)?" report-frozen":""}`} style={{...sticky(c.fieldname),...(c.fieldname===first?{paddingLeft:6+r.indent*14}:{})}}>{!q&&c.fieldname===first&&r.type==="header"&&(result.rows[i+1]?.indent??0)>r.indent&&<button type="button" className="report-fold" aria-expanded={!collapsed.has(i)} aria-label={`${collapsed.has(i)?"Expand":"Collapse"} ${value}`} onClick={()=>setCollapsed(old=>{const next=new Set(old);if(next.has(i))next.delete(i);else next.add(i);return next;})}>{collapsed.has(i)?"▸":"▾"}</button>}{r.type==="data"&&r.links?.[c.fieldname]&&value?<button type="button" className="report-drill-link" title="Open source document in a new tab" onClick={()=>{const link=r.links![c.fieldname];openInNewTab(link.doctype,link.name);}}>{value}</button>:value}</td>;})}</tr>;})}</tbody></table></div>}
    {result.notes?.map((note,i)=><p className="report-note" key={i}>{note}</p>)}<p className="report-note">Generated {result.generated_at}</p>
  </div>;
}
