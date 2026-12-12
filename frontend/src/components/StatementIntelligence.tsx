import {useEffect,useRef,useState} from "react";
import {api,errorMessage,lookupContext,type FinancialLayoutInfo,type FinancialStatementResult} from "../api";
import {statementMetrics,validPeriod,highlightedStatementRows,statementComparison} from "../executiveIntelligence";

/** Use the same permission-checked native statement runner as the financial centre. */
export default function StatementIntelligence(){
 const today=new Date().toISOString().slice(0,10);
 const [layouts,setLayouts]=useState<FinancialLayoutInfo[]>([]),[layout,setLayout]=useState("");
 const [from,setFrom]=useState(today.slice(0,8)+"01"),[to,setTo]=useState(today),[asOf,setAsOf]=useState(today),[budget,setBudget]=useState("");
 const [loaded,setLoaded]=useState<{signature:string;data:FinancialStatementResult}|null>(null),[column,setColumn]=useState(""),[rows,setRows]=useState<string[]>([]);
 const [comparison,setComparison]=useState("");
 const [busy,setBusy]=useState(false),[error,setError]=useState("");
 const sequence=useRef(0),scope=lookupContext();
 const signature=JSON.stringify([scope,layout,from,to,asOf,budget]);
 const result=loaded?.signature===signature?loaded.data:null;
 useEffect(()=>{let active=true;setLayouts([]);setLayout("");api.financialLayouts().then(x=>{if(active&&scope===lookupContext()){setLayouts(x);if(x.length===1)setLayout(x[0].id);}}).catch(e=>{if(active&&scope===lookupContext())setError(errorMessage(e));});return()=>{active=false;};},[scope]);
 useEffect(()=>{++sequence.current;setLoaded(null);setRows([]);setColumn("");setComparison("");setBusy(false);setError("");return()=>{++sequence.current;};},[signature]);
 async function run(){if(!layouts.some(x=>x.id===layout)||!validPeriod({from,to})||!validPeriod({from:asOf,to:asOf})||busy)return;
  const ticket=++sequence.current;const live=()=>ticket===sequence.current&&scope===lookupContext();setBusy(true);setError("");setLoaded(null);setRows([]);setColumn("");setComparison("");
  try{const data=await api.runFinancialReport(layout,{from_date:from,to_date:to,as_of_date:asOf,budget_name:budget.trim()||undefined});if(live()){setLoaded({signature,data});const numeric=data.columns.filter(c=>!["text","blank"].includes(c.type));if(numeric.length===1){setColumn(numeric[0].code);setRows(highlightedStatementRows(data,numeric[0].code));}}}catch(e){if(live())setError(errorMessage(e));}finally{if(live())setBusy(false);}
 }
 const available=result?.columns.filter(c=>!["text","blank"].includes(c.type))||[];
 const choices=result?.rows.filter(r=>statementMetrics(result,column,[r.code]).length>0)||[];
 const metrics=result?statementMetrics(result,column,rows):[];
 const compared=result?statementComparison(result,column,comparison,rows):[];
 return <section className="panel executive-intelligence"><h2>Governed financial statement indicators</h2><p className="muted">Select a saved financial layout, run it and choose its published cells. Values retain their original report units; no inferred profitability, ratios or cash-flow calculations.</p>
 <div className="executive-controls"><label>Saved layout<select value={layout} onChange={e=>setLayout(e.target.value)}><option value="">Select layout</option>{layouts.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}</select></label><label>From<input type="date" value={from} onChange={e=>setFrom(e.target.value)}/></label><label>To<input type="date" value={to} onChange={e=>setTo(e.target.value)}/></label><label>As at<input type="date" value={asOf} onChange={e=>setAsOf(e.target.value)}/></label><label>Budget name (if required)<input value={budget} onChange={e=>setBudget(e.target.value)}/></label><button className="rbtn primary" disabled={busy||!layout||!validPeriod({from,to})||!validPeriod({from:asOf,to:asOf})} onClick={()=>void run()}>{busy?"Running…":"Run statement"}</button></div>
 {error&&<p role="alert" className="error">{error}</p>}{!layouts.length&&!error&&<p className="muted">No accessible saved layouts. Use Financial Reporting Centre to configure one.</p>}
 {result&&<><p className="muted">{result.name} · Base currency: {result.base_currency||"not supplied"} · {result.filters.from_date} to {result.filters.to_date} · As at {result.filters.as_of_date||"not supplied"}. Formula cells may have other units.</p><label>Statement column<select value={column} onChange={e=>{setColumn(e.target.value);setRows(highlightedStatementRows(result,e.target.value));setComparison("");}}><option value="">Select column</option>{available.map(c=><option key={c.code} value={c.code}>{c.caption} ({c.period_label})</option>)}</select></label>
 {column&&<div className="executive-controls"><label>Native comparison column<select value={comparison} onChange={e=>setComparison(e.target.value)}><option value="">None</option>{available.filter(c=>c.code!==column).map(c=><option key={c.code} value={c.code}>{c.caption} ({c.period_label})</option>)}</select></label><button type="button" className="rbtn" onClick={()=>setRows(highlightedStatementRows(result,column))}>Use highlighted statement rows</button></div>}
 {column&&<details open><summary>Pick statement indicators ({rows.length}/8)</summary><div className="executive-picker">{choices.map(r=><label key={r.code}><input type="checkbox" checked={rows.includes(r.code)} disabled={!rows.includes(r.code)&&rows.length>=8} onChange={e=>setRows(old=>e.target.checked?[...old,r.code]:old.filter(x=>x!==r.code))}/>{r.description} ({r.code})</label>)}</div></details>}
 <div className="statement-metrics">{metrics.map(m=><div key={m.code}><small>{m.label} ({m.code})</small><strong>{m.value.toLocaleString(undefined,{maximumFractionDigits:8})}</strong><small>{m.column} · {m.period} · native report value</small>{comparison&&<small>{compared.find(x=>x.code===m.code)?`${compared.find(x=>x.code===m.code)!.column} (${compared.find(x=>x.code===m.code)!.period}): ${compared.find(x=>x.code===m.code)!.value.toLocaleString(undefined,{maximumFractionDigits:8})}`:"Comparison cell unavailable"}</small>}</div>)}</div></>}
 </section>;
}
