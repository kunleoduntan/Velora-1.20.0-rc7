/** Executive presentation layer: do not aggregate ledger rows or invent financial KPIs. */
import type { ReportDefinition, ReportResultData } from "./api";
import type { VisualModule } from "./visualisation";
const defaults: Record<string,string[]> = {
 schoolone:["School Enrollment Register Summary", "School Attendance Record Summary", "School Fee Settlement Position", "School Published Subject Performance"],
 finance:["Trial Balance","Financial Control Reconciliation","Customer Credit Exposure","Collections Priority"],
 hr:["Headcount Analysis","Recruitment Pipeline","Attendance Summary","Leave Utilisation"],
 payroll:["Payroll Cost Analysis","Statutory Deductions Summary","Payroll Variance","Payroll Register"],
 inventory:["Stock Balance","Stock Movement Summary","Stock Ageing","Batch Expiry"],
 procurement:["Supplier Dependency","Quotation Comparison"],
 sales:["Sales and Purchases Trend","Sales Margin Analysis","Customer Concentration"],
 assets:["Fixed Asset Reconciliation","Fixed Asset Book Reconciliation"],
 treasury:["Cash Outlook","Debt Portfolio","Liquidity Forecast","Debt Maturity Ladder"],
 administration:["Admin Request Status","Admin Renewal Status","Admin Facility Work Orders","Admin Contract Status"],
 projects:["Project Portfolio Status","Project Milestone Status","Project Task Status","Project Risk Status"],
 tax:["VAT Return","WHT Register","Tax Obligation Calendar","Tax Return Summary"],

 carematrix:["CareMatrix Appointment Activity","CareMatrix Admission Activity","CareMatrix Laboratory Activity","CareMatrix Pharmacy Activity"],
 energyone:["Tank Measurement Status","Drilling Downtime Summary","Operational Exception Severity","Operational Downtime Summary"],
};
// Explicitly audited report definitions; a report declaring arbitrary date filters is not enough.
const periodReports=new Set(["School Attendance Record Summary", "School Admission Application Summary", "School Admission Offer Summary", "School Nursery Observation Summary", "School Clinic Visit Summary", "School Hostel Allocation Summary", "School Library Loan Summary"] .concat(["Trial Balance","Headcount Analysis","Recruitment Pipeline","Attendance Summary","Payroll Cost Analysis","Statutory Deductions Summary","Sales Margin Analysis","Stock Movement Summary","CareMatrix Appointment Activity","CareMatrix Admission Activity","CareMatrix Laboratory Activity","CareMatrix Emergency Activity","CareMatrix Theatre Activity","CareMatrix Pharmacy Activity","CareMatrix Invoice Activity","CareMatrix Remittance Activity","Leave Utilisation","Separation and Attrition","HMO Authorization Turnaround","HMO Denial Analysis","CareMatrix Financial Event Reconciliation","CareMatrix Stock Issue Activity"]));
// Only compare published summaries of known period reports. No implied payroll prorating.
const schoolPeriodCounts=["School Attendance Record Summary","School Admission Application Summary","School Admission Offer Summary","School Nursery Observation Summary","School Clinic Visit Summary","School Hostel Allocation Summary","School Library Loan Summary"];
const compareReports=new Set(["Headcount Analysis","Recruitment Pipeline",...schoolPeriodCounts]);
export const maxWidgets=4;
// Curated presets refer to existing native reports only. Permission-filtered catalogue is authoritative.
const presetDefinitions: Record<string,{label:string;reports:string[]}[]> = {
 schoolone:[{"label":"Executive Management Centre","reports":["School Enrollment Register Summary","School Attendance Record Summary","School Fee Settlement Position","School Published Subject Performance"]},{"label":"Financial Management Centre","reports":["School Fee Settlement Position","School Outstanding Fees","School Fee Concession Register","School Draft Fee Billing Summary"]},{"label":"Academic Performance Centre","reports":["School Published Subject Performance","School Published Academic Results","School Enrollment Register Summary","School Published Teacher Workload"]},{"label":"Admission Management Centre","reports":["School Admission Application Summary","School Admission Offer Summary","School Enrollment Register Summary","School Enrollment Integrity"]},{"label":"Attendance and Teacher Centre","reports":["School Attendance Record Summary","School Published Teacher Workload"]},{"label":"Nursery Development Centre","reports":["School Nursery Observation Summary"]},{"label":"Student Services Centre","reports":["School Library Loan Summary","School Transport Assignment Summary","School Hostel Allocation Summary","School Clinic Visit Summary"]}],
 finance:[{label:"Financial control",reports:defaults.finance},{label:"Collections and credit",reports:["Customer Credit Exposure","Collections Priority"]},{label:"Posting controls",reports:["Posting Integrity Audit","Internal Bank Transfer Reconciliation","Financial Control Exception Register","Financial Control Readiness"]}],
 hr:[{label:"Workforce and recruitment",reports:defaults.hr},{label:"People development and retention",reports:["Performance Rating Distribution","Training Register","Separation and Attrition","Leave Utilisation"]}],
 payroll:[{label:"Payroll cost and deductions",reports:defaults.payroll},{label:"Employee financing",reports:["Employee Loan Register","Employee Advance Register","Payroll Variance"]}],
 inventory:[{label:"Inventory position",reports:defaults.inventory},{label:"Availability and movement",reports:["Stock Availability","Stock Movement Summary","Goods in Transit","Reorder Status"]}],
 procurement:[{label:"Supplier intelligence",reports:defaults.procurement}],
 sales:[{label:"Sales performance",reports:defaults.sales},{label:"Customer intelligence",reports:["Customer Concentration","Customer Segments","Sales Margin Analysis"]}],
 assets:[{label:"Asset financial controls",reports:[...defaults.assets,"Fixed Asset Maintenance Cost"]}],
 treasury:[{label:"Liquidity and exposure",reports:defaults.treasury},{label:"Borrowing and maturity",reports:["Debt Portfolio","Debt Maturity Ladder","Facility Utilisation and Headroom","Overdue Repayments"]}],
 administration:[{label:"Administrative operations",reports:defaults.administration}],
 projects:[{label:"Portfolio delivery status",reports:defaults.projects}],
 tax:[{label:"Statutory obligations",reports:defaults.tax}],
 carematrix:[{label:"Hospital activity",reports:defaults.carematrix},{label:"Clinical operations",reports:["CareMatrix Emergency Activity","CareMatrix Theatre Activity","CareMatrix Laboratory Activity","CareMatrix Pharmacy Activity"]},{label:"HMO and revenue cycle",reports:["CareMatrix Invoice Activity","CareMatrix Remittance Activity","HMO Authorization Turnaround","HMO Denial Analysis"]},{label:"Standalone activity and reconciliation",reports:["CareMatrix Financial Event Reconciliation","CareMatrix Stock Issue Activity","CareMatrix Invoice Activity","CareMatrix Remittance Activity"]}],
 energyone:[{label:"Operational command",reports:defaults.energyone},{label:"Exception management",reports:["Operational Exception Severity","Operational Exception Status","Operational Downtime Summary","Drilling Downtime Summary"]},{label:"Asset reliability and integration",reports:["Maintenance Request Summary","Maintenance Work Order Summary","Operational Exceptions by Facility","Integration Reconciliation Summary"]}],
};
export function executivePresets(module:VisualModule){
 const definitions=Object.hasOwn(presetDefinitions,module.id)?presetDefinitions[module.id]:[];
 return definitions.map(p=>({label:p.label,order:permittedSelection(module,p.reports)})).filter(p=>p.order.length>0);
}
export const widgetHeightOptions=[0,320,480,640] as const;
export function validWidgetHeight(v:unknown):v is number{return typeof v==="number"&&widgetHeightOptions.some(x=>x===v);}
export function refreshDelay(minutes:unknown,visible:boolean,running:boolean,hasRun:boolean):number|null{
 return visible&&!running&&hasRun&&(minutes===5||minutes===15)?minutes*60000:null;
}
export function defaultExecutiveReports(module:VisualModule):string[]{
 const allowed=new Set(module.reports.map(r=>r.name));
 return (Object.hasOwn(defaults,module.id)?defaults[module.id]:[]).filter(n=>allowed.has(n)).slice(0,maxWidgets);
}
export function permittedSelection(module:VisualModule,names:string[]):string[]{
 const allowed=new Set(module.reports.map(r=>r.name));return [...new Set(names)].filter(n=>allowed.has(n)).slice(0,maxWidgets);
}
export interface Period{from:string;to:string}
const day=86400000;
function stamp(s:string){if(!/^\d{4}-\d{2}-\d{2}$/.test(s))return NaN;const n=Date.parse(s+"T00:00:00Z");return Number.isFinite(n)&&new Date(n).toISOString().slice(0,10)===s?n:NaN;}
export function validPeriod(p:Period){const a=stamp(p.from),b=stamp(p.to);return Number.isFinite(a)&&Number.isFinite(b)&&a<=b&&b-a<=365*day;}
export function previousPeriod(p:Period):Period|null{if(!validPeriod(p))return null;const a=stamp(p.from),b=stamp(p.to);return {from:new Date(a-(b-a)-day).toISOString().slice(0,10),to:new Date(a-day).toISOString().slice(0,10)};}
export type SchoolDashboardScope={school:string;academic_session?:string;academic_term?:string;campus?:string;school_class?:string};
const schoolReports=new Set(["School Admission Application Summary", "School Admission Offer Summary", "School Attendance Record Summary", "School Clinic Visit Summary", "School Draft Billing Readiness", "School Draft Fee Billing Summary", "School Enrollment Integrity", "School Enrollment Register Summary", "School Fee Concession Register", "School Fee Settlement Position", "School Hostel Allocation Summary", "School Library Loan Summary", "School Meal Enrollment Summary", "School Nursery Observation Summary", "School Outstanding Fees", "School Published Academic Results", "School Published Subject Performance", "School Published Teacher Workload", "School Transport Assignment Summary"]);
export function executiveFilters(def:ReportDefinition,period:Period,schoolScope?:SchoolDashboardScope):{filters:Record<string,unknown>;periodApplied:boolean}|null{
 const periodApplied=periodReports.has(def.name)&&validPeriod(period)&&["from_date","to_date"].every(k=>def.filters.some(f=>f.fieldname===k&&f.fieldtype==="Date"&&!f.multiple));
 const filters:Record<string,unknown>=periodApplied?{from_date:period.from,to_date:period.to}:{};
 if(schoolScope&&!schoolReports.has(def.name))return null;
 if(schoolReports.has(def.name)){
  if(!schoolScope?.school||!def.filters.some(f=>f.fieldname==="school"&&f.fieldtype==="Link"&&f.options==="School"))return null;
  const dimensions={school:"School",academic_session:"Academic Session",academic_term:"Academic Term",campus:"Campus",school_class:"Class"} as const;
  for(const key of Object.keys(dimensions) as (keyof SchoolDashboardScope)[]){
   const selected=schoolScope[key];if(!selected)continue;
   // Never silently broaden a requested scope. Report definitions are the contract.
   if(!def.filters.some(f=>f.fieldname===key&&f.fieldtype==="Link"&&f.options===dimensions[key]&&!f.multiple))return null;
   filters[key]=selected;
  }
  if(["School Enrollment Integrity","School Draft Billing Readiness"].includes(def.name)&&validPeriod(period)&&def.filters.some(f=>f.fieldname==="as_of"&&f.fieldtype==="Date"))filters.as_of=period.to;
 }

 // Other required filters must have a defined default. Never guess a financial or operational scope.
 if(def.filters.some(f=>f.required&&!(f.fieldname in filters)&&(f.default===undefined||f.default===null||f.default==="")))return null;
 return {filters,periodApplied};
}
export function canCompare(name:string){return compareReports.has(name);}
export function numericValue(v:unknown):number|null{return (typeof v==="number"||(typeof v==="string"&&v.trim()!==""))&&Number.isFinite(Number(v))?Number(v):null;}
export function comparableSummary(current:ReportResultData,previous:ReportResultData|null){
 if(!previous||!canCompare(current.report_name)||current.report_name!==previous.report_name||current.company!==previous.company||current.currency!==previous.currency)return [];
 const currentMeasures=schoolPeriodCounts.includes(current.report_name)?executiveSummary(current):current.summary;
 const priorMeasures=schoolPeriodCounts.includes(previous.report_name)?executiveSummary(previous):previous.summary;
 return currentMeasures.flatMap(s=>{const matches=priorMeasures.filter(p=>p.label===s.label&&p.fieldtype===s.fieldtype);const c=numericValue(s.value),p=matches.length===1?numericValue(matches[0].value):null;return c===null||p===null||currentMeasures.filter(x=>x.label===s.label).length!==1?[]:[{label:s.label,previous:p,fieldtype:s.fieldtype||"Float"}];});
}
/** A donut only represents a complete, nonnegative, non-overlapping single series. */
export function donutSlices(rows:{label:string;values:(number|null)[]}[],totalRows:number){
 if(!rows.length||rows.length!==totalRows||new Set(rows.map(r=>r.label)).size!==rows.length||rows.some(r=>r.values.length!==1||r.values[0]===null||r.values[0]<0))return null;
 const total=rows.reduce((n,r)=>n+(r.values[0]??0),0);if(!Number.isFinite(total)||total<=0)return null;
 let offset=0;return rows.map(r=>{const share=(r.values[0]??0)/total*100;const x={label:r.label,value:r.values[0]!,share,offset};offset+=share;return x;});
}
/** Segments are broken at missing values rather than interpolating unknown business results. */
export function lineSegments(values:(number|null)[]):{index:number;value:number}[][]{
 const out:{index:number;value:number}[][]=[];let segment:{index:number;value:number}[]=[];
 values.forEach((v,index)=>{if(v===null){if(segment.length)out.push(segment);segment=[];}else segment.push({index,value:v});});if(segment.length)out.push(segment);return out;
}

/** Show only native published summaries or specific authoritative grand-total cells.
 * Do not sum chart rows (subsets, different units and incomplete cost coverage). */
const totalMeasures:Record<string,string[]>={
 ...Object.fromEntries([...defaults.administration,...defaults.projects,...schoolPeriodCounts,"School Enrollment Register Summary","School Draft Fee Billing Summary","School Transport Assignment Summary","School Meal Enrollment Summary"].map(name=>[name,["m_0"]])),
 "Trial Balance":["period_debit","period_credit","closing_debit","closing_credit"],
 "Payroll Cost Analysis":["gross_earnings","net_pay","employee_deductions","employer_contributions"],
};
export function executiveSummary(result:ReportResultData):ReportResultData["summary"]{
 const summary=[...result.summary];const keys=Object.hasOwn(totalMeasures,result.report_name)?totalMeasures[result.report_name]:[];
 const totals=result.rows.filter(r=>r.type==="total");
 if(totals.length!==1)return summary;
 for(const k of keys){const col=result.columns.find(c=>c.fieldname===k&&["Currency","Int","Float"].includes(c.fieldtype));
  if(!col||numericValue(totals[0].values[k])===null||summary.some(s=>s.label===col.label))continue;
  summary.push({label:col.label,value:totals[0].values[k],fieldtype:col.fieldtype});}
 return summary;
}

/** Layout contains presentation only; recheck current catalogue on every load. */
export function executiveLayout(module:VisualModule, raw:unknown):{order:string[];widths:Record<string,number>;heights?:Record<string,number>} {
 const data=raw&&typeof raw==="object"?raw as {order?:unknown;widths?:unknown;heights?:unknown}:{};
 const order=permittedSelection(module,Array.isArray(data.order)?data.order.filter((x):x is string=>typeof x==="string"):defaultExecutiveReports(module));
 const widths:Record<string,number>=Object.create(null);
 if(data.widths&&typeof data.widths==="object")for(const name of order){const w=(data.widths as Record<string,unknown>)[name];if(w===1||w===2)widths[name]=w;}
 const heights:Record<string,number>=Object.create(null);
 if(data.heights&&typeof data.heights==="object")for(const name of order){const h=(data.heights as Record<string,unknown>)[name];if(validWidgetHeight(h)&&h!==0)heights[name]=h;}
 return {order,widths,...(Object.keys(heights).length?{heights}:{})};
}
export function moveWidget(order:string[],name:string,offset:number){const i=order.indexOf(name),j=i+offset;if(i<0||j<0||j>=order.length)return order;const result=[...order];[result[i],result[j]]=[result[j],result[i]];return result;}
/** Native Cash Outlook cumulative net is not an actual cash balance. Fail closed on any incomplete or inconsistent bridge. */
export function cashExposureBridge(result:ReportResultData){
 if(result.report_name!=="Cash Outlook")return null;
 const labels=["Overdue","Due in 0-30 days","Due in 31-60 days","Due in 61-90 days","Due later"];
 const rows=result.rows.filter(r=>r.type==="data");
 if(rows.length!==labels.length||rows.some((r,i)=>r.values.when!==labels[i])||!["net","run"].every(k=>result.columns.some(c=>c.fieldname===k&&c.fieldtype==="Currency")))return null;
 let start=0;const points=[];
 for(const row of rows){const delta=numericValue(row.values.net),end=numericValue(row.values.run);if(delta===null||end===null||Math.abs(start+delta-end)>Math.max(0.000001,Math.abs(end)*Number.EPSILON*8))return null;points.push({label:String(row.values.when),start,end,delta});start=end;}
 return points;
}
/** Published recruitment stage totals are a snapshot, NOT a conversion funnel. */
export function recruitmentStages(result:ReportResultData){
 if(result.report_name!=="Recruitment Pipeline")return null;
 const totals=result.rows.filter(r=>r.type==="total");if(totals.length!==1)return null;
 const stages=["Applied","Screening","Shortlisted","Assessment","Interview","Reference Check","Offer","Hired","Rejected","Withdrawn"];
 const values=stages.map((label,i)=>({label,value:result.columns.some(c=>c.fieldname===`s${i}`&&c.label===label&&c.fieldtype==="Int")?numericValue(totals[0].values[`s${i}`]):null}));
 const total=numericValue(totals[0].values.total);
 return total!==null&&values.every(v=>v.value!==null&&Number.isSafeInteger(v.value)&&v.value>=0)&&values.reduce((n,v)=>n+v.value!,0)===total?values:null;
}

/** A personal what-if target, never a company-approved budget or an inferred performance rating. */
export function targetProgress(actual:unknown,target:unknown){
 const a=numericValue(actual),t=numericValue(target);
 if(a===null||t===null||a<0||t<=0)return null;
 const percent=a/t*100;if(!Number.isFinite(percent))return null;return {percent,arc:Math.min(100,percent)};
}

/** Reorder only existing authorised widgets; external drag payloads are ignored. */
export function dropWidget(order:string[],source:string,target:string){
 const from=order.indexOf(source),to=order.indexOf(target);
 if(from<0||to<0||from===to)return order;
 const next=[...order];next.splice(from,1);next.splice(to,0,source);return next;
}
/** Explicit native statement cell selection, never inferred ratios or sums. */
export function statementMetrics(result:import("./api").FinancialStatementResult,column:string,codes:string[]){
 const cols=result.columns.filter(c=>c.code===column);if(cols.length!==1||["text","blank"].includes(cols[0].type))return [];
 return [...new Set(codes)].slice(0,8).flatMap(code=>{const rows=result.rows.filter(r=>r.code===code);if(rows.length!==1||["text","blank","heading"].includes(rows[0].type))return [];const r=rows[0],v=r.values[column];if(typeof v!=="number"||!Number.isFinite(v))return [];return [{code,label:r.description,value:v,period:cols[0].period_label,column:cols[0].caption}];});
}
/** Pick published highlighted rows only on explicit user request. No guessed accounting categories. */
export function highlightedStatementRows(result:import("./api").FinancialStatementResult,column:string){
 return statementMetrics(result,column,result.rows.filter(r=>r.bold===true).map(r=>r.code)).map(m=>m.code);
}
/** Native comparison cells are displayed independently; no client-side budget or ratio formula. */
export function statementComparison(result:import("./api").FinancialStatementResult,column:string,comparison:string,codes:string[]){
 if(!comparison||column===comparison)return [];
 const main=new Set(statementMetrics(result,column,codes).map(m=>m.code));
 return statementMetrics(result,comparison,codes).filter(m=>main.has(m.code));
}
