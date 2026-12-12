/** Shared deterministic draft-only preview helpers. No posting, database access or policy evaluation. */
import type { FormApi } from './clientScripts';
type Row = Record<string, unknown>;
export const numeric = (v: unknown) => v !== null && v !== undefined && v !== '' && (typeof v === 'number' || typeof v === 'string') && Number.isFinite(Number(v));
export const n = (v: unknown) => numeric(v) ? Number(v) : 0;
export function round(v: number, digits = 2): number | null {
  if (!Number.isFinite(v)) return null;
  const scale = 10 ** digits;
  return Math.sign(v) * Math.round((Math.abs(v) + Number.EPSILON * Math.max(1,Math.abs(v))) * scale) / scale;
}
export const draft = (frm: FormApi, doctype: string) => frm.meta.name === doctype && Number(frm.doc.docstatus || 0) === 0;
export const rows = (frm: FormApi, table: string): Row[] => Array.isArray(frm.doc[table]) ? frm.doc[table] as Row[] : [];
export const sum = (rs: Row[], field: string) => rs.reduce((s,r)=>s+n(r[field]),0);
export const complete = (rs: Row[], field: string) => rs.every(r=>numeric(r[field]));
export function set(frm: FormApi, values: Row) {
  for (const [key,value] of Object.entries(values)) if (frm.meta.fields.some(f=>f.fieldname===key) && !Object.is(frm.doc[key],value)) frm.set_value(key,value);
}
export function setRow(frm: FormApi, table: string, i: number, values: Row) {
  for (const [k,v] of Object.entries(values)) if (rows(frm,table)[i] && !Object.is(rows(frm,table)[i][k],v)) frm.set_table_value(table,i,k,v);
}
/** Quantity multiplied by net unit rate; order lines use full precision until the server quantizes stored values. */
export function orderLine(row: Row, exchange: unknown, discounts = true) {
  const qty = Number(row.quantity), rate = Number(row.rate), pct = discounts ? n(row.discount_percentage) : 0, disc = discounts ? n(row.discount_amount) : 0;
  if (!numeric(row.quantity) || !numeric(row.rate) || qty<=0 || rate<0 || pct<0 || pct>=100 || disc<0 || rate*(1-pct/100)-disc<0) return {amount:null,base_rate:null,base_amount:null};
  const amount=qty*(rate*(1-pct/100)-disc), fx=Number(exchange);
  return {amount:round(amount,6),base_rate:numeric(exchange)&&fx>0?round(rate*fx):null,base_amount:numeric(exchange)&&fx>0?round(amount*fx):null};
}
export function inclusiveMonths(a: unknown,b: unknown) {
  if (typeof a!=='string'||typeof b!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(a)||!/^\d{4}-\d{2}-\d{2}$/.test(b)||a>b) return null;
  return (Number(b.slice(0,4))-Number(a.slice(0,4)))*12 + Number(b.slice(5,7))-Number(a.slice(5,7))+1;
}

/** Elapsed time matching naive server wall-clock arithmetic; do not mix aware and naive timestamps. */
export function elapsedHours(a: unknown,b: unknown): number | null {
  if(typeof a!=='string'||typeof b!=='string')return null;
  const pattern=/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?$/;
  if(!pattern.test(a)||!pattern.test(b))return null;
  const aware=(s:string)=>/(?:Z|[+-]\d{2}:\d{2})$/.test(s);
  if(aware(a)!==aware(b))return null;
  const parse=(s:string)=>Date.parse(s.replace(' ','T')+(aware(s)?'':'Z'));
  const h=(parse(b)-parse(a))/3600000;
  return Number.isFinite(h)&&h>=0?round(h):null;
}
/** Pure quality reading preview. Missing/invalid values remain unavailable. */
export function qualityOutcome(r: Row): 'Pass'|'Fail'|null {
  if(r.kind==='Pass/Fail')return r.passed===true||n(r.passed)===1?'Pass':'Fail';
  if(!numeric(r.reading))return null;
  const bound=(v:unknown)=>v===null||v===undefined||v===''||numeric(v);
  if(!bound(r.min_value)||!bound(r.max_value))return null;
  const lo=numeric(r.min_value)?n(r.min_value):-Infinity,hi=numeric(r.max_value)?n(r.max_value):Infinity;
  if(lo>hi)return null;
  return n(r.reading)>=lo&&n(r.reading)<=hi?'Pass':'Fail';
}
/** Manual deferred tax preview. Database prior-period balances and approval are not inferred. */
export function deferredTaxLine(r:Row) {
  if(!numeric(r.financial_carrying_amount)||!numeric(r.tax_base)||!numeric(r.tax_rate)||n(r.tax_rate)<0||n(r.tax_rate)>100)return null;
  const diff=round(n(r.financial_carrying_amount)-n(r.tax_base));if(diff===null)return null;
  const kind=diff>0?'Taxable':diff<0?'Deductible':'None';
  const gross=round(Math.abs(diff)*n(r.tax_rate)/100);if(gross===null)return null;
  const recognise=n(r.recognise_deferred_tax_asset)===1||r.recognise_deferred_tax_asset===true;
  if(kind==='Deductible'&&recognise&&!String(r.recoverability_basis||'').trim())return null;
  return {temporary_difference:diff,difference_type:kind,gross_deferred_tax:gross,recognised_deferred_tax:kind==='Taxable'||(kind==='Deductible'&&recognise)?gross:0};
}

/** Draft IFRS 16 preview matching the existing lessee controller's periodic discounting.
 * Server Decimal arithmetic, account checks and final amortisation validation remain authoritative. */
export function leasePreview(payments: Row[], annualRate: unknown, frequency: unknown, timing: unknown, start: unknown, end: unknown) {
  const months: Record<string,number> = {Monthly:1, Quarterly:3, 'Half-yearly':6, Yearly:12};
  const step=months[String(frequency)];
  if(!step || !numeric(annualRate)||n(annualRate)<0||!payments.length||payments.length>600||typeof start!=='string'||typeof end!=='string'||start>=end||!['Arrears','In Advance'].includes(String(timing||'Arrears')))return null;
  let previous='';
  for(const p of payments){if(typeof p.due_date!=='string'||p.due_date<start||p.due_date>end||p.due_date<=previous||!numeric(p.payment_amount)||n(p.payment_amount)<=0)return null;previous=p.due_date;}
  const rate=n(annualRate)*step/1200, advance=timing==='In Advance';
  const pv=round(payments.reduce((s,p,i)=>s+n(p.payment_amount)/Math.pow(1+rate,i+(advance?0:1)),0));
  if(pv===null)return null;
  let opening=pv;const schedule=[];
  for(let i=0;i<payments.length;i++){
    let interest=advance&&i===0?0:round(opening*rate);if(interest===null)return null;
    let principal=n(payments[i].payment_amount)-interest,closing=opening-principal;
    if(principal<=0)return null;
    if(i===payments.length-1){if(Math.abs(closing)>0.01000001)return null;principal=opening;interest=n(payments[i].payment_amount)-principal;closing=0;}
    schedule.push({opening_liability:opening,interest_expense:interest,principal_reduction:principal,closing_liability:closing});opening=closing;
  }
  return {present_value:pv,schedule};
}

/** Run an explicit read-only server calculation against the current draft.
 * Do not apply an answer after editing, changing documents, submitting or a newer request. */
const pendingPreviews = new WeakMap<FormApi,number>();
type PreviewState = { snapshot: string; context: string; retry: () => Promise<void>; auto: boolean; attempted: string };
const successfulPreviews = new WeakMap<FormApi,PreviewState>();
const contextOf = (frm: FormApi) => frm.preview_context?.() ?? '';
export function previewIsStale(frm: FormApi): boolean {
  const state=successfulPreviews.get(frm);
  return !!state && (state.context!==contextOf(frm) || state.snapshot!==JSON.stringify(frm.doc));
}
export function refreshStalePreview(frm: FormApi): Promise<void> | undefined {
  const state=successfulPreviews.get(frm);
  if (state && state.context===contextOf(frm) && previewIsStale(frm)) return state.retry();
}
/** Only explicitly enabled, previously requested previews may refresh automatically. */
export function autoRefreshStalePreview(frm: FormApi): Promise<void> | undefined {
  const state=successfulPreviews.get(frm);
  if (!state?.auto || state.context!==contextOf(frm) || !previewIsStale(frm)) return;
  const snapshot=JSON.stringify(frm.doc);
  if (state.attempted===snapshot) return; // don't repeatedly retry a rejected input
  state.attempted=snapshot;
  return state.retry();
}
export function resetPreviewState(frm: FormApi) {
  pendingPreviews.set(frm,(pendingPreviews.get(frm)||0)+1);
  successfulPreviews.delete(frm);
}
export function serverPreviewButton(frm: FormApi, doctype: string, label: string, request: (doc: Row)=>Promise<Row>, apply: (result: Row)=>void, notify: (message:string)=>void, options: {autoRefresh?: boolean; readOnly?: boolean} = {}) {
  const allowed=()=>draft(frm,doctype)&&(options.readOnly||frm.doc.approval_status!=='Approved')&&!frm.doc.posting_batch;
  if(!allowed())return;
  const run = async()=>{
    if(!allowed())return;
    const current=frm.doc, snapshot=JSON.stringify(current), context=contextOf(frm), ticket=(pendingPreviews.get(frm)||0)+1;
    pendingPreviews.set(frm,ticket);
    const valid=()=>pendingPreviews.get(frm)===ticket&&contextOf(frm)===context&&allowed()&&frm.doc===current&&JSON.stringify(frm.doc)===snapshot;
    try {
      const result=await request(JSON.parse(snapshot));
      if(!valid())return;
      apply(result);
      if(options.readOnly)return; // display-only result: never mark form values current or register automatic refresh
      const updated=JSON.stringify(frm.doc);
      successfulPreviews.set(frm,{snapshot:updated, context, retry:run, auto:!!options.autoRefresh, attempted:updated});
      frm.set_preview_status?.();
    } catch(e) {
      if(valid())notify(e instanceof Error?e.message:String(e));
    }
  };
  frm.add_button(label,run);
}
