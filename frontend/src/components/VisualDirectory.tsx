import {useState} from "react";
import {directoryPage} from "../visualDirectory";
import type {ReactNode} from "react";
/** The complete catalogue stays searchable; only a small page of links is mounted. */
export default function VisualDirectory<T extends {name:string}>({items,label,size=12,render,grid}:{items:T[];label:string;size?:number;render:(item:T)=>ReactNode;grid?:string}) {
  const [query,setQuery]=useState("");const [page,setPage]=useState(0);
  const visible=directoryPage(items,query,page,size);
  return <div className="viz-directory">
    {items.length>size&&<div className="viz-directory-controls"><input type="search" value={query} onChange={e=>{setQuery(e.target.value);setPage(0);}} aria-label={`Search ${label}`} placeholder={`Search ${label}…`}/><small className="muted">{visible.matches} of {items.length}</small></div>}
    <div className={grid}>{visible.items.map(render)}</div>
    {!visible.matches&&<p className="muted">No matching {label}.</p>}
    {visible.pages>1&&<div className="viz-directory-controls"><button type="button" className="rbtn" disabled={visible.page===0} onClick={()=>setPage(visible.page-1)} aria-label={`Previous ${label}`}>Previous</button><small>Page {visible.page+1} of {visible.pages}</small><button type="button" className="rbtn" disabled={visible.page+1===visible.pages} onClick={()=>setPage(visible.page+1)} aria-label={`Next ${label}`}>Next</button></div>}
  </div>;
}
