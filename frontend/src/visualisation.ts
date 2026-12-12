/** Visualisation navigation derives exclusively from the current authorised catalogue.
 * Presentation only: no alternative accounting/clinical query or calculation engine. */
import type { DocTypeInfo } from "./types";
import type { AppHubDefinition, HubOverviewWidget, ReportInfo, ReportResultData } from "./api";
export interface VisualModule { id: string; title: string; documents: DocTypeInfo[]; reports: ReportInfo[]; widgets: HubOverviewWidget[] }
const names: Record<string,string> = {finance:"Finance",hr:"HR",payroll:"Payroll",administration:"Administration",inventory:"Inventory",procurement:"Procurement",sales:"Sales",assets:"Fixed Assets",treasury:"Treasury",budgeting:"Budgeting",tax:"Tax",projects:"ProjectOne",carematrix:"CareMatrix",energyone:"EnergyOne",governance:"Governance",pmsone:"PMSOne",schoolone:"SchoolOne"};
const order = Object.keys(names);
const appIds: Record<string,string> = {velora_admin:"administration",velora_projectone:"projects",velora_governance:"governance",carematrix:"carematrix",energyone:"energyone",pmsone:"pmsone",velora_schoolone:"schoolone"};
const payroll = /^(Payroll|Salary|Employee (Loan|Advance|Rent)|Statutory Remittance)/;
export function documentArea(t: DocTypeInfo): string {
  if (Object.hasOwn(appIds,t.app)) return appIds[t.app];
  if (t.app === "velora_erp") {
    if (payroll.test(t.name)) return "payroll";
    if (t.module === "HR" || /^(Employee|Department|Branch|Designation)\b/.test(t.name)) return "hr";
    if (t.module === "Debt and Treasury" || t.module === "Investments") return "treasury";
    if (t.module === "Tax Management") return "tax";
    if (t.module === "Finance") {
      if (/^(Inventory|Stock |Warehouse|Batch$|Serial Number|Cycle Count|Unit of Measure|Quality Inspection|Opening Stock|Item Group)/.test(t.name)) return "inventory";
      if (/^(Purchase |Supplier|Request for Quotation|Material Request|Landed Cost)/.test(t.name)) return "procurement";
      if (/^(Sales |Customer|Delivery Note|Waybill)/.test(t.name)) return "sales";
      if (/^Fixed Asset/.test(t.name)) return "assets";
      if (/^(Budget|Financial Budget)/.test(t.name)) return "budgeting";
      return "finance";
    }
  }
  // JSON encoding avoids collisions between user-created module names and app IDs.
  return `module:${JSON.stringify([t.app,t.module])}`;
}
const reportAreas: Record<string,string> = {
  "Customer Ledger":"finance", "Customer Statement":"finance", "Supplier Ledger":"finance", "Supplier Statement":"finance",
  "Customer Credit Exposure":"finance", "Employee Ledger":"payroll", "Statutory Remittance Posting Audit":"payroll",
  "VAT Return":"tax", "Sales and Purchases Trend":"sales", "Cash Outlook":"treasury", "Collections Priority":"finance",
  "Supplier Dependency":"procurement", "Customer Concentration":"sales", "Customer Segments":"sales",
};
const priority: Record<string,string[]> = {finance:["Trial Balance","Account Ledger","Financial Control Reconciliation"],hr:["Headcount Analysis","Recruitment Pipeline","Attendance Summary"],payroll:["Payroll Cost Analysis","Payroll Register","Payroll Variance"],inventory:["Stock Balance","Stock Movement Summary","Stock Ageing","Batch Expiry"],procurement:["Quotation Comparison","Supplier Dependency"],sales:["Sales Margin Analysis","Sales Quotation Register"],assets:["Fixed Asset Reconciliation"],treasury:["Debt Portfolio","Liquidity Forecast"],carematrix:["CareMatrix Appointment Activity","CareMatrix Admission Activity","CareMatrix Laboratory Activity"]};
const countSources: Record<string,string[]> = {finance:["Account","Financial Control Exception"],hr:["Employee","Job Requisition"],payroll:["Payroll Run"],inventory:["Inventory Item","Warehouse"],sales:["Sales Order","Customer"],procurement:["Purchase Order","Supplier"],assets:["Fixed Asset"],treasury:["Financing Facility"],budgeting:["Financial Budget"],projects:["Project","Project Milestone","Project Task","Project Risk"],administration:["Request","Contract","Renewal Register","Facility Work Order","Administrative Vehicle"],carematrix:["Patient Appointment","Patient Admission"],energyone:["Tank","Operational Facility","Operational Exception Record","Operational Maintenance Request"],governance:["Board Action","Governance Obligation"]};
const statusSources: Record<string,string[]> = {payroll:["Payroll Run"],assets:["Fixed Asset"],treasury:["Financing Facility"],projects:["Project","Project Milestone","Project Task","Project Risk"],administration:["Request","Renewal Register","Facility Work Order"],carematrix:["Patient Appointment"]};
export function visualModules(types: DocTypeInfo[], reports: ReportInfo[], hubs: AppHubDefinition[] = []): VisualModule[] {
  const byDoc = new Map(types.map(t=>[t.name,t]));
  const byReport = new Map(reports.map(r=>[r.name,r]));
  const modules = new Map<string,VisualModule>();
  const ensure = (id:string,title:string) => { let m=modules.get(id); if(!m){m={id,title,documents:[],reports:[],widgets:[]};modules.set(id,m);}return m; };
  for(const t of types){const id=documentArea(t);ensure(id,names[id] || `${t.module || "Documents"} · ${t.app || "Application"}`).documents.push(t);}
  for(const r of reports){const t=byDoc.get(r.ref_doctype); if(!t) continue; // no inferred access from report names alone
    const id=t.app==="velora_erp" ? reportAreas[r.name] || documentArea(t) : documentArea(t);
    ensure(id,names[id] || `${t.module || "Documents"} · ${t.app || "Application"}`).reports.push(r);
  }
  for(const m of modules.values()){
    const allowedDocs=new Set(m.documents.map(t=>t.name)), allowedReports=new Set(m.reports.map(r=>r.name));
    for(const target of countSources[m.id] || []) if(allowedDocs.has(target)) m.widgets.push({id:`count:${target}`,kind:"count",target,label:`${target} records`,exclude_cancelled:byDoc.get(target)?.is_submittable});
    for(const target of statusSources[m.id] || []) if(allowedDocs.has(target)) m.widgets.push({id:`status:${target}`,kind:"status",target,label:`${target} by status`,exclude_cancelled:byDoc.get(target)?.is_submittable});
    for(const h of hubs) for(const w of h.overview || []){
      const source=w.kind==="report" ? byDoc.get(byReport.get(w.target)?.ref_doctype || "") : byDoc.get(w.target);
      if(source?.app!==h.app || (w.kind==="report" ? !allowedReports.has(w.target) : !allowedDocs.has(w.target))) continue;
      if(!m.widgets.some(x=>x.kind===w.kind && x.target===w.target && x.label===w.label) && m.widgets.length<8) m.widgets.push({...w,id:`${h.id}:${w.id}`,exclude_cancelled:w.kind!=="report" && !!source?.is_submittable && !w.submitted_only});
    }
    const p=priority[m.id] || [];
    m.reports.sort((a,b)=> (p.includes(a.name)?p.indexOf(a.name):999)-(p.includes(b.name)?p.indexOf(b.name):999)||a.name.localeCompare(b.name));
    m.documents.sort((a,b)=>a.name.localeCompare(b.name));
  }
  return [...modules.values()].sort((a,b)=>(order.includes(a.id)?order.indexOf(a.id):999)-(order.includes(b.id)?order.indexOf(b.id):999)||a.title.localeCompare(b.title));
}
export const visualHash=(id:string,report?:string)=>`#/visualisation/${encodeURIComponent(id)}${report?`?${new URLSearchParams({report})}`:""}`;
/** Allowlisted report projections only. No aggregation, inferred amounts or total/subtotal double-counting. */
const chartSpecs: Record<string,{labels:string[]; values:string[]; extraLabels?:string[]; mode?:"line"|"donut"; singleCurrency?:boolean}> = {
  "School Enrollment Register Summary":{"labels":["label"],"values":["m_0"]},
  "School Attendance Record Summary":{"labels":["label"],"values":["m_0"]},
  "School Admission Application Summary":{"labels":["label"],"values":["m_0"]},
  "School Draft Fee Billing Summary":{"labels":["label"],"values":["m_0"]},
  "School Library Loan Summary":{"labels":["label"],"values":["m_0"]},
  "School Hostel Allocation Summary":{"labels":["label"],"values":["m_0"]},
  "School Transport Assignment Summary":{"labels":["label"],"values":["m_0"]},
  "School Nursery Observation Summary":{"labels":["label"],"values":["m_0"]},
  "School Admission Offer Summary":{"labels":["label"],"values":["m_0"]},
  "School Clinic Visit Summary":{"labels":["label"],"values":["m_0"]},
  "School Meal Enrollment Summary":{"labels":["label"],"values":["m_0"]},
  "School Published Subject Performance":{"labels":["school_class"],"extraLabels":["subject","academic_term"],"values":["average_score"]},
  "School Published Teacher Workload":{"labels":["teacher"],"extraLabels":["academic_term"],"values":["scheduled_slots"]},
  "School Fee Settlement Position":{"labels":["academic_term"],"extraLabels":["currency"],"values":["invoiced","settled","outstanding"],"singleCurrency":true},
  "School Outstanding Fees":{"labels":["student"],"extraLabels":["invoice","currency"],"values":["outstanding"],"singleCurrency":true},
  "School Fee Concession Register":{"labels":["student"],"extraLabels":["bill","currency"],"values":["gross","concession","net"],"singleCurrency":true},
  "School Published Academic Results":{"labels":["student"],"extraLabels":["subject","term"],"values":["score"]},
  "Admin Request Status":{labels:["label"],values:["m_0"]},
  "Admin Renewal Status":{labels:["label"],values:["m_0"]},
  "Admin Facility Work Orders":{labels:["label"],values:["m_0"]},
  "Admin Contract Status":{labels:["label"],values:["m_0"]},
  "Project Portfolio Status":{labels:["label"],values:["m_0"]},
  "Project Milestone Status":{labels:["label"],values:["m_0"]},
  "Project Task Status":{labels:["label"],values:["m_0"]},
  "Project Risk Status":{labels:["label"],values:["m_0"]},
  "Trial Balance":{labels:["account"],values:["period_debit","period_credit"]},
  "Appointment Activity":{labels:["group"],values:["count"]},
  "CareMatrix Appointment Activity":{labels:["group"],values:["count"],mode:"donut"},
  "CareMatrix Admission Activity":{labels:["group"],values:["count"],mode:"donut"},
  "CareMatrix Laboratory Activity":{labels:["group"],values:["count"],mode:"donut"},
  "CareMatrix Emergency Activity":{labels:["group"],values:["count"],mode:"donut"},
  "CareMatrix Theatre Activity":{labels:["group"],values:["count"],mode:"donut"},
  "CareMatrix Invoice Activity":{labels:["group"],extraLabels:["currency"],values:["count"]},
  "CareMatrix Financial Event Reconciliation":{labels:["group"],extraLabels:["currency"],values:["count"]},
  "CareMatrix Stock Issue Activity":{labels:["group"],extraLabels:["medication"],values:["count"]},
  "Maintenance Request Summary":{labels:["label"],values:["m_0"]},
  "Maintenance Work Order Summary":{labels:["label"],values:["m_0"]},
  "Operational Exceptions by Facility":{labels:["label"],values:["m_0"]},
  "Integration Reconciliation Summary":{labels:["label"],values:["m_0"]},
  "CareMatrix Remittance Activity":{labels:["group"],values:["count"]},
  "CareMatrix Pharmacy Activity":{labels:["group"],values:["count"],mode:"donut"},
  "Tank Measurement Status":{labels:["label"],values:["m_0"],mode:"donut"},
  "Operational Exception Severity":{labels:["label"],values:["m_0"]},
  "Operational Exception Status":{labels:["label"],values:["m_0"]},
  "Operational Downtime Summary":{labels:["label"],values:["m_1"]},
  "Drilling Downtime Summary":{labels:["label"],values:["m_0"]},
  "Sales and Purchases Trend":{labels:["month"],values:["sales","purchases"],mode:"line"},
  "Cash Outlook":{labels:["when"],values:["inflow","outflow","net"]},
  "Collections Priority":{labels:["customer"],extraLabels:["invoice"],values:["left"]},
  "Recruitment Pipeline":{labels:["title"],extraLabels:["requisition"],values:["total","s7"]},
  "Attendance Summary":{labels:["employee_name"],extraLabels:["employee"],values:["present","absent","leave"]},
  "Statutory Deductions Summary":{labels:["name"],extraLabels:["type","code"],values:["amount"]},
  "Supplier Dependency":{labels:["party"],values:["amount"],mode:"donut"},
  "Customer Concentration":{labels:["party"],values:["amount"],mode:"donut"},
  "Admission Activity":{labels:["group"],values:["count"]},
  "Headcount Analysis":{labels:["department","designation","branch","grade","employee_type"],values:["closing"],mode:"donut"},
  "Leave Utilisation":{labels:["employee_name"],extraLabels:["employee"],values:["total","unpaid"]},
  "Performance Rating Distribution":{labels:["department"],values:["r0","r1","r2","r3","r4"]},
  "Payroll Variance":{labels:["employee_name"],extraLabels:["employee"],values:["prev_gross","cur_gross"]},
  "Batch Expiry":{labels:["item_code"],extraLabels:["warehouse","batch"],values:["days_left"]},
  "HMO Authorization Turnaround":{labels:["hmo"],values:["average_hours"]},
  "HMO Denial Analysis":{labels:["hmo"],extraLabels:["category"],values:["claims"]},
  "Payroll Cost Analysis":{labels:["group"],values:["gross_earnings","net_pay","total_employer_cost"]},
  "Stock Ageing":{labels:["item_code"],extraLabels:["warehouse"],values:["oldest_days"]},
  "Quotation Comparison":{labels:["item_code"],extraLabels:["supplier","quotation"],values:["lead_time_days"]},
  "Stock Balance":{labels:["item_code"],extraLabels:["warehouse","batch","serial_number"],values:["stock_value"]},
  "Stock Movement Summary":{labels:["item_code"],extraLabels:["warehouse","batch","serial_number"],values:["value_increase","value_decrease","net_value"]},
  "Sales Margin Analysis":{labels:["sales_invoice"],extraLabels:["item_code"],values:["net_sales_base","gross_profit_base"]},
  "Fixed Asset Reconciliation":{labels:["account"],extraLabels:["balance_type"],values:["register_balance","ledger_balance","variance"]},
};
export function reportProjection(name:string,result:ReportResultData){
  const spec=chartSpecs[name]; if(!Object.hasOwn(chartSpecs,name) || result.report_name!==name) return null;
  if(spec.singleCurrency){
    const currencies=new Set(result.rows.filter(r=>r.type==="data").map(r=>r.values.currency));
    if(currencies.size!==1||[...currencies].some(c=>typeof c!=="string"||!c.trim()))return null;
  }
  const columns=new Map(result.columns.map(c=>[c.fieldname,c]));
  const label=spec.labels.find(k=>columns.has(k));
  const series=spec.values.map(k=>columns.get(k));
  if(!label || series.some(c=>!c || !["Currency","Int","Float"].includes(c.fieldtype))) return null;
  const measures=series.filter((c):c is NonNullable<typeof c>=>!!c);
  let totalRows=0,section:unknown=null;
  const rows:{label:string;values:(number|null)[]}[]=[];
  for(const r of result.rows){
    if(r.type==="header")section=r.values[label];
    else if(r.type==="subtotal"||r.type==="total")section=null;
    else if(r.type==="data"){
      totalRows++;
      if(rows.length>=12)continue;
      rows.push({label:[section,r.values[label],...(spec.extraLabels || []).map(k=>r.values[k])].filter(v=>v!==null&&v!==undefined&&v!=="").join(" · ")||"Not set",values:measures.map(c=>{const v=r.values[c.fieldname];return (typeof v==="number" || (typeof v==="string"&&v.trim()!=="")) && Number.isFinite(Number(v))?Number(v):null;})});
    }
  }
  return {series:measures,rows,totalRows,mode:spec.mode || "bar" as const};
}
