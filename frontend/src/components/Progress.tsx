/** Small activity indicator for work that takes more than a moment (checks, imports, alignment, batch creation).
 *  Indeterminate unless `value` (0-100) is given. Announced to screen readers; the motion stops when the user prefers reduced motion. */
export default function Progress({ label, value, steps, step }: { label: string; value?: number; steps?: string[]; step?: number }) {
  const known = typeof value === "number";
  return (
    <div className="v-progress" role="progressbar" aria-busy="true" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={known ? Math.round(value!) : undefined}>
      <div className="v-progress-track"><div className={"v-progress-bar" + (known ? "" : " indeterminate")} style={known ? { width: `${Math.max(3, Math.min(100, value!))}%` } : undefined} /></div>
      <div className="v-progress-label">{label}{steps && typeof step === "number" ? <small> · step {Math.min(step + 1, steps.length)} of {steps.length}: {steps[Math.min(step, steps.length - 1)]}</small> : null}</div>
    </div>
  );
}
