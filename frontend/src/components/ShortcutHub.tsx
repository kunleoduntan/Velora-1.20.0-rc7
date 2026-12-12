import { shortcutLink } from "../shortcutNavigation";
import { useMemo, useState } from "react";
import type { DocTypeInfo } from "../types";
import type { ReportInfo } from "../api";
import type { Hub, HubItem } from "../hubs";
import { getPins, getRecents, search, shortcutCatalogue, togglePin } from "../shortcuts";
import type { Shortcut } from "../shortcuts";
import Icon from "../ui/Icon";

const PAGE_SIZE = 18, GROUP_SIZE = 12;
/** Compact application directory. Only the current page of shortcuts is rendered. */
export default function ShortcutHub({ types, reports = [], hubs = [], roles = [] }: { types: DocTypeInfo[]; reports?: ReportInfo[]; hubs?: {hub: Hub; items: HubItem[]}[]; roles?: string[] }) {
  const [term, setTerm] = useState(""), [pins, setPins] = useState(getPins);
  const [group, setGroup] = useState(""), [page, setPage] = useState(0), [groupPage, setGroupPage] = useState(0);
  const [kind, setKind] = useState("all");
  const catalogue = useMemo(() => shortcutCatalogue(types,reports,hubs,roles), [types,reports,hubs,roles]);
  const byHref = useMemo(() => new Map(catalogue.map(s => [s.href,s])), [catalogue]);
  const groups = useMemo(() => { const m = new Map<string,number>(); for (const s of catalogue) m.set(s.group,(m.get(s.group) ?? 0)+1); return [...m.entries()]; }, [catalogue]);
  const activeGroup = groups.some(([g]) => g === group) ? group : "";
  const found = useMemo(() => search(catalogue, term).filter(s => (!activeGroup || !!term.trim() || s.group === activeGroup) && (kind === "all" || s.kind === kind)), [catalogue, term, activeGroup, kind]);
  const favourites = pins.flatMap(h => byHref.has(h) ? [byHref.get(h)!] : []);
  const recents = [...new Set(getRecents().map(h => byHref.has(h) ? h : h.startsWith("#/app/") ? h.split("/").slice(0,3).join("/") : h))].flatMap(h => byHref.has(h) ? [byHref.get(h)!] : []);
  const browsing = !!activeGroup || !!term.trim() || kind !== "all";
  const pages = Math.max(1,Math.ceil(found.length/PAGE_SIZE)), current = Math.min(page,pages-1);
  const groupPages = Math.max(1,Math.ceil(groups.length/GROUP_SIZE)), gp = Math.min(groupPage,groupPages-1);
  const visible = found.slice(current*PAGE_SIZE,(current+1)*PAGE_SIZE);
  const sections = new Map<string,Shortcut[]>();
  for (const s of visible) { const key = `${s.group} · ${s.section || "Shortcuts"}`; (sections.get(key) ?? sections.set(key,[]).get(key)!).push(s); }
  const pin = (href: string) => setPins(togglePin(href));
  const choose = (name: string) => { setGroup(name); setTerm(""); setKind("all"); setPage(0); };
  const item = (s: Shortcut) => <li key={s.href} className="sh-item">
    <a className="sh-destination" {...shortcutLink(s.href)} title={s.label}><span className="sh-symbol"><Icon name={s.kind === "report" ? "chart" : s.kind === "centre" ? "grid" : "book"} size={16}/></span><span>{s.label}</span><span className="sh-external" aria-hidden="true">↗</span></a>
    {s.canCreate && <a className="sh-new" {...shortcutLink(`${s.href}/new`)} title={`New ${s.label}`} aria-label={`New ${s.label}`}><Icon name="plus" size={15}/></a>}
    <button type="button" className="sh-pin" aria-pressed={pins.includes(s.href)} aria-label={`${pins.includes(s.href) ? "Unpin" : "Pin"} ${s.label}`} onClick={() => pin(s.href)}>{pins.includes(s.href) ? "★" : "☆"}</button>
  </li>;
  const pager = (n:number, max:number, change:(n:number)=>void, label:string) => max > 1 && <div className="sh-pager"><button type="button" className="rbtn" disabled={n===0} onClick={()=>change(n-1)} aria-label={`Previous ${label}`}><Icon name="left"/> Previous</button><span>Page {n+1} of {max}</span><button type="button" className="rbtn" disabled={n+1===max} onClick={()=>change(n+1)} aria-label={`Next ${label}`}>Next <Icon name="right"/></button></div>;
  const quick = (label:string, entries:Shortcut[]) => entries.length > 0 && <details className="sh-quick"><summary>{label}<span>{entries.length}</span></summary><ul className="sh-list">{entries.map(item)}</ul></details>;
  return <div className="panel shortcut-hub">
    <header className="sh-heading"><div><h1>Shortcut Hub</h1><p className="muted">Your company’s application directory. Open any shortcut in a new tab.</p></div><span className="sh-total">{catalogue.length} shortcuts</span></header>
    <div className="sh-controls"><div className="sh-search-wrap"><Icon name="search" size={19}/><input className="sh-search" type="search" placeholder="Find a register, report or workspace…" aria-label="Search shortcuts" value={term} onChange={e=>{setTerm(e.target.value);setPage(0);}}/></div><label className="sh-filter"><span>Type</span><select aria-label="Shortcut type" value={kind} onChange={e=>{setKind(e.target.value);setPage(0);}}><option value="all">All shortcuts</option><option value="doctype">Registers</option><option value="report">Reports</option><option value="centre">Workspaces</option></select></label></div>
    {!browsing && <><div className="sh-quick-grid">{quick("Pinned shortcuts",favourites)}{quick("Recent shortcuts",recents)}</div><h2 className="sh-section-title">Browse applications</h2><div className="sh-groups">{groups.slice(gp*GROUP_SIZE,(gp+1)*GROUP_SIZE).map(([name,count])=><button key={name} type="button" className="sh-group" onClick={()=>choose(name)}><span className="sh-symbol"><Icon name="folder" size={20}/></span><span><strong>{name}</strong><small>{count} shortcuts</small></span><Icon name="right" size={16}/></button>)}</div>{pager(gp,groupPages,setGroupPage,"applications")}{groups.length===0 && <p className="muted">No shortcuts available for this company.</p>}</>}
    {browsing && <div className="sh-results"><div className="sh-result-head"><button type="button" className="rbtn" onClick={()=>choose("")}><Icon name="left"/> Applications</button><h2>{term.trim()?"Search results":activeGroup || "All applications"}</h2><span className="muted">{found.length} matches</span></div>{!found.length && <p className="muted">Nothing matches “{term}”.</p>}{[...sections].map(([section,items])=><section key={section} className="sh-section"><h3>{section}</h3><ul className="sh-list">{items.map(item)}</ul></section>)}{pager(current,pages,setPage,"shortcuts")}</div>}
  </div>;
}
