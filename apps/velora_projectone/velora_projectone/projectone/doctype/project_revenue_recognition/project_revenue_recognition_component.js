/* Revenue recognition is a proposal/review surface; posting remains in Finance. */
(function () {
  "use strict";
  if (!window.Velora || !window.Velora.registerFormComponent || !window.React) return;
  const h=window.React.createElement;
  const fmt=(v,c)=>{
    const n=Number(v||0); if(!Number.isFinite(n)) return "—";
    try{return new Intl.NumberFormat(undefined,{style:"currency",currency:c||"USD",maximumFractionDigits:0}).format(n)}
    catch(_){return `${c||""} ${n.toLocaleString()}`;}
  };
  function ProjectRevenueRecognition({doc}) {
    const currency=doc.currency||"USD";
    const progress= Math.max(0,Math.min(100,Number(doc.progress_percent||0)));
    return h("section",{className:"p1-revenue-recognition"},
      h("header",null,h("span",{className:"p1-eyebrow"},"REVENUE & PROFIT RECOGNITION"),
        h("h2",null,doc.performance_obligation||doc.project||"Project recognition proposal"),
        h("p",null,`${doc.recognition_method||"Recognition method pending"} · ${doc.period_end||"Period not set"}`)),
      h("div",{className:"p1-finance-grid"},[
        ["Measured progress",`${progress.toFixed(1)}%`],
        ["Cumulative revenue",fmt(doc.cumulative_revenue,currency)],
        ["Current period revenue",fmt(doc.current_period_revenue,currency)],
        ["Current period profit",fmt(doc.current_period_profit,currency)],
        ["Forecast total profit",fmt(doc.forecast_total_profit,currency)],
        ["Forecast margin",`${Number(doc.forecast_margin_percent||0).toFixed(1)}%`]
      ].map(([label,value])=>h("article",{className:"p1-fin-metric",key:label},h("span",null,label),h("strong",null,value)))),
      h("div",{className:"p1-recognition-progress"},h("div",{className:"p1-recognition-progress-fill",style:{width:`${progress}%`}})),
      doc.potential_onerous_contract_loss?h("p",{className:"p1-fin-negative"},"Potential forecast contract loss — finance review required."):null,
      h("p",{className:"p1-finance-note"},"This is a reviewable calculation proposal, not a posted accounting result. Verify the approved performance-obligation policy, source data and period before approval. VeloraERP Finance remains responsible for accounting recognition and all ledger postings."));
  }
  window.Velora.registerFormComponent("Project Revenue Recognition",ProjectRevenueRecognition,"velora_projectone");
})();
