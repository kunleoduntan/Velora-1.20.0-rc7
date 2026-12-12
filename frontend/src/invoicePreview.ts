/** Preview only: authoritative tax, pricing, exchange rates and posting remain server-side. */
import type { FormApi } from "./clientScripts";
const finite = (v: unknown): v is number | string => v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v));
const money = (v: number) => Math.round((v + Number.EPSILON) * 100) / 100;
export function invoiceLinePreview(row: Record<string, unknown>) {
  const qty=Number(row.quantity), rate=Number(row.rate), pct=Number(row.discount_percentage||0), discount=Number(row.discount_amount||0);
  if(!finite(row.quantity)||!finite(row.rate)||qty<=0||rate<=0||!Number.isFinite(pct)||!Number.isFinite(discount)||pct<0||pct>=100||discount<0) return null;
  const effective=rate*(1-pct/100)-discount;
  if(effective<0)return null;
  const amount=money(effective*qty), taxRate=Number(row.tax_rate||0);
  return {amount, tax_amount: row.tax_account && Number.isFinite(taxRate) && taxRate>=0 ? money(amount*taxRate/100):undefined};
}
export function invoiceTotals(frm: FormApi) {
  if(!["Sales Invoice","Purchase Invoice"].includes(frm.meta.name)||Number(frm.doc.docstatus||0)!==0)return;
  const rows=Array.isArray(frm.doc.lines)?frm.doc.lines:[];
  if(!rows.every((r: Record<string,unknown>)=>finite(r.amount))) {
    for(const k of ["net_amount","tax_amount","grand_total","base_net_amount","base_tax_amount","base_grand_total"]) if(frm.meta.fields.some(f=>f.fieldname===k)&&frm.doc[k]!==null)frm.set_value(k,null);
    return;
  }
  const net=money(rows.reduce((s: number,r: Record<string,unknown>)=>s+Number(r.amount),0)),tax=money(rows.reduce((s: number,r: Record<string,unknown>)=>s+Number(r.tax_amount||0),0));
  const ex=Number(frm.doc.exchange_rate);
  const totals:Record<string,number|null>={net_amount:net,tax_amount:tax,grand_total:money(net+tax)};
  if(Number.isFinite(ex)&&ex>0)Object.assign(totals,{base_net_amount:money(net*ex),base_tax_amount:money(tax*ex),base_grand_total:money((net+tax)*ex)});
  else Object.assign(totals,{base_net_amount:null,base_tax_amount:null,base_grand_total:null});
  for(const [k,v] of Object.entries(totals)) if(frm.meta.fields.some(f=>f.fieldname===k)&&!Object.is(frm.doc[k],v))frm.set_value(k,v);
}
