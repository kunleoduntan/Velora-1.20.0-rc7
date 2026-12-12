import { useState, useRef } from "react";
import type { CompanyEntry } from "../api";
import Icon from "../ui/Icon";
import Popover from "../ui/Popover";

/** "ACTIVE COMPANY" selector: pick another company without signing in again. */
export default function CompanySwitcher({ companies, activeId, defaultId = null, onSwitch, onDefault, onRefresh }: { companies: CompanyEntry[]; activeId: string | null; defaultId?: string | null; onSwitch: (id: string) => void | Promise<void>; onDefault?: (id: string | null) => void | Promise<void>; onRefresh?: () => Promise<void> }) {
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [verified, setVerified] = useState(!onRefresh);
  const pending = useRef(false);
  async function perform(action: () => void | Promise<void>, done?: () => void) {
    if (pending.current) return;
    pending.current = true; setBusy(true); setError("");
    try { await action(); done?.(); } catch (e) { setError(e instanceof Error ? e.message : "Company operation failed"); } finally { pending.current = false; setBusy(false); }
  }
  const accessible = companies.filter(c => c.status === "active" && c.roles.length > 0);
  const filtered = accessible.filter(c => `${c.name} ${c.id} ${c.tenant}`.toLowerCase().includes(query.trim().toLowerCase()));
  const active = accessible.find((c) => c.id === activeId);
  return (
    <Popover className="company-pop" align="right" trigger={(p) => (
      <button type="button" className="company-btn" {...p} title={active?.name} onClick={() => {
        p.onClick();
        if (!p["aria-expanded"] && onRefresh && !refreshing) {
          setVerified(false); setRefreshing(true); setError("");
          void onRefresh().then(() => setVerified(true), e => setError(e instanceof Error ? e.message : "Unable to verify company access")).finally(() => setRefreshing(false));
        }
      }}>
        <span className="company-avatar" aria-hidden="true">{active?.name.slice(0,2).toUpperCase() ?? "CO"}</span><span className="company-caption"><span className="company-label">ACTIVE COMPANY</span>
        <span className="company-name">{active?.name ?? "Select a company"}</span><small>{active ? `${active.id} · ${active.tenant}` : "Company workspace"}</small></span><Icon name="down" size={14} />
      </button>
    )}>
      {(close) => (
        <div><div className="company-picker-head"><strong>Switch company</strong><small>{verified ? `${accessible.length} accessible ${accessible.length === 1 ? "company" : "companies"}` : "Verifying company access…"}</small><input type="search" aria-label="Search companies" placeholder="Search name, code or group" disabled={refreshing || !verified} value={query} onChange={e => setQuery(e.target.value)} /></div>{error && <div role="alert" className="error">{error}</div>}<ul aria-label="Companies">
          {verified && !refreshing && filtered.map((c) => (
            <li key={c.id}>
              <button type="button" aria-current={c.id === activeId ? "true" : undefined} disabled={busy || c.status !== "active"} className={c.id === activeId ? "on" : ""}
                onClick={() => { if (c.id !== activeId) void perform(() => onSwitch(c.id), () => { setQuery(""); close(); }); else close(); }}>
                <strong>{c.name}{c.id === activeId && <Icon name="check" size={15}/>}</strong>
                <small>{c.id} · {c.tenant}{c.id === defaultId ? " · Default" : ""}</small><small>{c.roles.join(", ")}</small>
              </button>
              {onDefault && c.status === "active" && (
                <button type="button" className="rbtn company-default" aria-label={c.id === defaultId ? `Clear default company ${c.name}` : `Make ${c.name} the default company`}
                  disabled={busy} onClick={() => void perform(() => onDefault(c.id === defaultId ? null : c.id))}>{c.id === defaultId ? "Default ✓" : "Make default"}</button>
              )}
            </li>
          ))}
        </ul>{refreshing && <p role="status" className="muted company-picker-head">Checking accessible companies…</p>}{verified && !refreshing && !filtered.length && <p className="muted company-picker-head">No matching companies.</p>}{!verified && !refreshing && <p className="muted company-picker-head">Close and reopen the selector to retry.</p>}</div>
      )}
    </Popover>
  );
}
