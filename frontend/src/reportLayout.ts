import type { ReportColumn, ReportResultData } from "./api";

export type ReportLayout = { order: string[]; visibility: Record<string, boolean>; widths: Record<string, number>; hideBlank: boolean; freezeFirst: boolean; freezeCount: number };
export const defaultLayout = (): ReportLayout => ({order: [], visibility: {}, widths: {}, hideBlank: true, freezeFirst: true, freezeCount: 1});
export const isBlank = (v: unknown) => v == null || (typeof v === "string" && v.trim() === "");
export function normalizeLayout(raw: unknown): ReportLayout {
  const p = raw && typeof raw === "object" ? raw as Partial<ReportLayout> : {};
  const entries = (v: unknown) => v && typeof v === "object" && !Array.isArray(v) ? Object.entries(v) : [];
  const freezeCount=typeof p.freezeCount==="number" && Number.isInteger(p.freezeCount) && p.freezeCount>=0 && p.freezeCount<=8 ? p.freezeCount : p.freezeFirst===false?0:1;
  return {order: Array.isArray(p.order) ? [...new Set(p.order.filter(x => typeof x === "string"))] : [],
    visibility: Object.fromEntries(entries(p.visibility).filter(([,v]) => typeof v === "boolean")),
    widths: Object.fromEntries(entries(p.widths).filter(([,v]) => typeof v === "number" && Number.isFinite(v) && v >= 64 && v <= 640)),
    hideBlank: p.hideBlank !== false, freezeFirst: freezeCount>0, freezeCount};
}
export function orderedColumns(columns: ReportColumn[], order: string[]): ReportColumn[] {
  if (!columns.length) return [];
  const [first,...rest] = columns;
  const byName = new Map(rest.map(c => [c.fieldname,c]));
  const out = [first];
  for (const key of order) { const c = byName.get(key); if (c) { out.push(c); byName.delete(key); } }
  return [...out,...byName.values()];
}
export function blankColumns(result: ReportResultData): Set<string> {
  if (!result.rows.some(r => r.type !== "spacer")) return new Set();
  const candidates = new Set(result.columns.map(c => c.fieldname));
  for (const row of result.rows) {
    if (row.type === "spacer") continue;
    for (const [k,v] of Object.entries(row.values)) if (!isBlank(v)) candidates.delete(k);
    if (!candidates.size) break;
  }
  return candidates;
}
export function visibleColumns(result: ReportResultData, layout: ReportLayout, blanks = blankColumns(result)): ReportColumn[] {
  const totals = result.rows.some(r => r.type === "subtotal" || r.type === "total");
  return orderedColumns(result.columns,layout.order).filter((c,i) => {
    if (i === 0) return true; // first column owns report hierarchy labels in Desk and Excel
    const explicit = Object.hasOwn(layout.visibility,c.fieldname) ? layout.visibility[c.fieldname] : undefined;
    if (explicit !== undefined) return explicit;
    const financial = /^(debit|credit|balance|opening_balance|closing_balance|net_balance|total|grand_total)$/.test(c.fieldname);
    return !layout.hideBlank || !blanks.has(c.fieldname) || financial || (totals && c.total === "sum");
  });
}
export function moveColumn(columns: ReportColumn[], order: string[], from: string, to: string): string[] {
  const keys = orderedColumns(columns,order).map(c=>c.fieldname);
  const i=keys.indexOf(from), j=keys.indexOf(to);
  if(i<=0 || j<=0 || i===j) return keys;
  keys.splice(i,1); keys.splice(j,0,from); return keys;
}
/** Fold only explicitly indented report groups; never mutate row indices or totals. */
export function foldedRows(rows: ReportResultData["rows"], collapsed: Set<number>): number[] {
  let boundary: number | null = null; const visible: number[]=[];
  for(let i=0;i<rows.length;i++) { const r=rows[i];
    if(boundary!==null && r.indent>boundary) continue;
    if(boundary!==null && r.type==="spacer") continue;
    boundary=null; visible.push(i);
    if(r.type==="header" && collapsed.has(i)) boundary=r.indent;
  }
  return visible;
}

export function frozenOffsets(fields:string[], count:number, widthOf:(field:string)=>number): Record<string,number> {
  let offset=0; const entries:[string,number][]=[];
  for(const field of fields.slice(0,Math.max(0,Math.min(8,count)))) { entries.push([field,offset]); offset+=widthOf(field); }
  return Object.fromEntries(entries);
}

/** Exact same capped width as a full scan; once the cap is reached no later value can increase it. */
export function reportColumnWidth(result: ReportResultData, column: ReportColumn, format:(value:unknown, type:string)=>string, min=64, max=640):number {
  let n=column.label.length+3;
  for (const row of result.rows) {
    if (Math.round(n*7+14)>=max) break;
    n=Math.max(n,format(row.values[column.fieldname],column.fieldtype).length+(column.fieldname===result.columns[0]?.fieldname?row.indent*2:0)+2);
  }
  return Math.min(max,Math.max(min,Math.round(n*7+14)));
}
