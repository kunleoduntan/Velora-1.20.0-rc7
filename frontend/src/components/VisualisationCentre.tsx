import { shortcutLink, shortcutHref } from "../shortcutNavigation";
import {useRef,useState} from "react";
import { visualHash, type VisualModule } from "../visualisation";
import StatementIntelligence from "./StatementIntelligence";
import ExecutiveIntelligence from "./ExecutiveIntelligence";
import HubOverview from "./HubOverview";
import ReportView from "./ReportView";
import Icon from "../ui/Icon";
import VisualDirectory from "./VisualDirectory";
export function VisualisationSidebar({module,report,modules}:{module?:VisualModule;report?:string;modules:VisualModule[]}) {
  return <>
    <div className="visualisation-nav"><a {...shortcutLink("#/hub")}>← Operational Desk</a></div>
    {module&&<><div className="visualisation-nav"><h3>{module.title}</h3><a href={visualHash(module.id)} className={!report?"active":""}>Overview</a></div>
    {!!module.reports.length&&<div className="visualisation-nav"><h3>Analytical reports</h3><VisualDirectory key={module.id} items={module.reports} label="sidebar reports" size={8} render={r=><a key={r.name} className={r.name===report?"active":""} {...shortcutLink(visualHash(module.id,r.name))}>{r.name}</a>}/></div>}
    <div className="visualisation-nav"><h3>Dashboard tools</h3><a {...shortcutLink("#/dashboards")}>Dashboard Designer</a></div></>}
    <div className="visualisation-nav"><h3>Other modules</h3>{modules.filter(m=>m.id!==module?.id).map(m=><a key={m.id} {...shortcutLink(visualHash(m.id))}>{m.title}</a>)}</div>
  </>;
}
export default function VisualisationCentre({module,report,initial,catalogue="ready"}:{module?:VisualModule;report?:string;initial?:Record<string,string>;catalogue?:"loading"|"ready"|"failed"}) {
  const root=useRef<HTMLDivElement>(null);const [screenError,setScreenError]=useState("");
  async function present(){setScreenError("");try{if(document.fullscreenElement===root.current)await document.exitFullscreen();else if(root.current?.requestFullscreen)await root.current.requestFullscreen();else throw Error("Full-screen presentation is not supported by this browser.");}catch(e){setScreenError(e instanceof Error?e.message:"Unable to enter full-screen mode.");}}
  if(!module&&catalogue==="loading") return <div className="panel" role="status" aria-live="polite">Loading the list of modules you may open. On a slow connection this can take a moment.</div>;
  if(!module&&catalogue==="failed") return <div className="panel" role="alert"><p>The server did not return the list of modules, so this page cannot be built. The server may be busy or the connection dropped.</p><button type="button" className="rbtn" onClick={()=>window.location.reload()}>Try again</button></div>;
  if(!module) return <div className="panel" role="status">This visualisation is unavailable, or the authorised catalogue is still loading.</div>;
  const selected=report?module.reports.find(r=>r.name===report):null;
  const financialModule=["finance","treasury","budgeting"].includes(module.id);
  return <div className="visualisation-centre" ref={root}><header className="viz-heading"><div><p className="muted">Visualisation / {module.title}</p><h1>{module.title} {report?"Analytics":"Overview"}</h1><p className="muted">Current company · authorised records and registered reports</p></div><div className="viz-heading-actions"><button className="rbtn" type="button" onClick={()=>void present()}>Toggle presentation mode</button> <a className="rbtn" {...shortcutLink("#/dashboards")}>Dashboard Designer</a></div></header>{screenError&&<p role="alert">{screenError}</p>}
  {report ? selected ? <ReportView key={selected.name} name={selected.name} initial={initial} visualisation/> : catalogue==="loading" ? <p role="status">Loading authorised reports…</p> : <p className="panel error" role="alert">This report is not available in the selected module.</p> : <>
  {financialModule&&<section className="panel"><h2>Financial statements and governed layouts</h2><p className="muted">Use the native financial reporting centre for profitability, cash flow and financial statements. No proxy figures are calculated here.</p><a {...shortcutLink("#/financial-centre")}>Open Financial Reporting Centre</a></section>}
  {financialModule&&<StatementIntelligence/>}
  {!!module.widgets.length&&catalogue!=="loading"&&<HubOverview widgets={module.widgets} shortcutHref={shortcutHref} newTab={false}/>}
  <ExecutiveIntelligence key={module.id} module={module}/>
  <section className="panel viz-reports"><h2>Analytical reports</h2><p className="muted">Select a report to explore the actual data, filters, charts where available, and Excel export.</p>{!module.reports.length?<p className="muted">No registered reports are available to your account in this module. Use the existing Dashboard Designer to configure permitted data sources.</p>:<VisualDirectory key={module.id+":reports"} items={module.reports} label="analytical reports" grid="viz-report-grid" render={r=><a className="viz-report-card" key={r.name} {...shortcutLink(visualHash(module.id,r.name))}><Icon name="chart" size={20}/><strong>{r.name}</strong><small>{r.description || "Open report and analysis"}</small></a>}/>}</section>
  <section className="panel viz-registers"><h2>Operational registers</h2><VisualDirectory key={module.id+":registers"} items={module.documents} label="operational registers" size={18} grid="viz-register-grid" render={d=><a key={d.name} {...shortcutLink(`#/app/${encodeURIComponent(d.name)}`)}><Icon name="book" size={16}/><strong>{d.name}</strong><span aria-hidden="true">↗</span></a>}/></section></>}
  </div>;
}
