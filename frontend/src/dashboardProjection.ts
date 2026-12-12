/** Presentation only. Do not replace missing numbers with zero or sum unrelated series. */
export type DashboardDatum = { value?: string | number | null; count?: number; label?: string; [key: string]: unknown };
export function dashboardProjection(data: DashboardDatum[], requested: string) {
  const keys = [...new Set(data.flatMap(d => Object.keys(d).filter(k => !["value", "count", "label"].includes(k) && typeof d[k] === "number" && Number.isFinite(d[k]))))];
  const series = keys.length ? keys : ["count"];
  const rows = data.slice(0, 30).map(d => ({label: String(d.label ?? d.value ?? "(blank)"), values: series.map(k => typeof d[k] === "number" && Number.isFinite(d[k]) ? d[k] as number : null)}));
  const values = rows.flatMap(r => r.values).filter((v): v is number => v !== null);
  const signed = values.some(v => v < 0);
  const max = Math.max(1, ...values.map(Math.abs));
  const total = values.reduce((a,b) => a+b, 0);
  const completeDistribution = series.length === 1 && data.length === rows.length && values.length === rows.length && !signed && total > 0;
  const pie = requested === "pie" || requested === "doughnut";
  return {series, rows, max, signed, totalRows:data.length, total, kind: pie && !completeDistribution ? "bar" : requested, fallback: pie && !completeDistribution};
}
