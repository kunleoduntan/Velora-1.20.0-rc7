import { useCallback, useEffect, useState } from "react";
import { errorMessage, todos } from "../api";
import type { TodoItem, TodoList as TodoData } from "../api";

const VIEWS: [string, string][] = [["today", "Today"], ["overdue", "Overdue"], ["upcoming", "Upcoming"], ["mine", "All open"], ["assigned_by_me", "Assigned by me"], ["done", "Done"]];
const PRI = ["Low", "Medium", "High", "Urgent"];
const day = (d: string | null) => (d ? new Date(d + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "No date");

function Editor({ item, onSave, onCancel }: { item: Partial<TodoItem>; onSave: (b: Partial<TodoItem>) => void; onCancel: () => void }) {
  const [t, setT] = useState<Partial<TodoItem>>({ priority: "Medium", ...item });
  const [tags, setTags] = useState((item.tags || []).join(", ")), [step, setStep] = useState("");
  const list = t.checklist || [];
  return (
    <section className="admin-card">
      <div className="brc-bar">
        <label style={{ flex: 1 }}>What needs doing<input autoFocus value={t.title || ""} onChange={e => setT({ ...t, title: e.target.value })} /></label>
        <label>Due<input type="date" value={t.due_date || ""} onChange={e => setT({ ...t, due_date: e.target.value || null })} /></label>
        <label>Remind me<input type="date" value={t.remind_on || ""} onChange={e => setT({ ...t, remind_on: e.target.value || null })} /></label>
        <label>Priority<select value={t.priority} onChange={e => setT({ ...t, priority: e.target.value })}>{PRI.map(p => <option key={p}>{p}</option>)}</select></label>
        <label>Repeat<select value={t.repeat || ""} onChange={e => setT({ ...t, repeat: e.target.value || null })}><option value="">Never</option><option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option><option value="yearly">Yearly</option></select></label>
      </div>
      <div className="brc-bar">
        <label>Assign to (user)<input value={t.assigned_to || ""} placeholder="name@company.com" onChange={e => setT({ ...t, assigned_to: e.target.value || null })} /></label>
        <label>Tags (comma separated)<input value={tags} onChange={e => setTags(e.target.value)} /></label>
        <label>About document<input value={t.ref_doctype || ""} placeholder="Customer" onChange={e => setT({ ...t, ref_doctype: e.target.value || null })} /></label>
        <label>Document name<input value={t.ref_name || ""} onChange={e => setT({ ...t, ref_name: e.target.value || null })} /></label>
      </div>
      <label>Notes<textarea rows={3} style={{ width: "100%" }} value={t.notes || ""} onChange={e => setT({ ...t, notes: e.target.value })} /></label>
      <div>{list.map((c, i) => <div key={i}><label><input type="checkbox" checked={c.done} onChange={e => setT({ ...t, checklist: list.map((x, k) => k === i ? { ...x, done: e.target.checked } : x) })} /> {c.text}</label>{" "}
        <button className="rbtn" aria-label="Remove step" onClick={() => setT({ ...t, checklist: list.filter((_, k) => k !== i) })}>×</button></div>)}
        <input value={step} placeholder="Add a step and press Enter" onChange={e => setStep(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && step.trim()) { e.preventDefault(); setT({ ...t, checklist: [...list, { text: step.trim(), done: false }] }); setStep(""); } }} /></div>
      <div className="brc-bar"><button className="rbtn primary" disabled={!(t.title || "").trim()} onClick={() => onSave({ ...t, tags: tags.split(",").map(s => s.trim()).filter(Boolean) })}>Save</button><button className="rbtn" onClick={onCancel}>Cancel</button></div>
    </section>
  );
}

/** Personal and assigned tasks: due dates, priority, checklists, tags, repeating tasks, bulk actions, and a link to the document each is about. */
export default function TodoList() {
  const [view, setView] = useState("today"), [data, setData] = useState<TodoData | null>(null), [q, setQ] = useState(""), [tag, setTag] = useState(""), [pri, setPri] = useState("");
  const [edit, setEdit] = useState<Partial<TodoItem> | null>(null), [sel, setSel] = useState<string[]>([]), [error, setError] = useState(""), [quick, setQuick] = useState("");
  const load = useCallback(async () => { try { setData(await todos.list(view, { search: q, tag, priority: pri })); setError(""); } catch (e) { setError(errorMessage(e)); } }, [view, q, tag, pri]);
  useEffect(() => { void load(); setSel([]); }, [load]);
  const act = async (fn: () => Promise<unknown>) => { try { await fn(); await load(); } catch (e) { setError(errorMessage(e)); } };
  const save = (b: Partial<TodoItem>) => act(async () => { if (b.id) await todos.update(b.id, b); else await todos.create(b); setEdit(null); });
  const addQuick = () => { if (quick.trim()) void act(async () => { await todos.create({ title: quick.trim(), due_date: view === "today" ? new Date().toISOString().slice(0, 10) : null }); setQuick(""); }); };
  const items = data?.items || [];
  return (
    <div className="panel">
      <div className="page-head"><div><h1>To-Do List</h1><p className="muted">Your tasks and the ones assigned to you. Repeating tasks create the next one when you finish.</p></div><button className="rbtn primary" onClick={() => setEdit({})}>New to-do</button></div>
      <div className="brc-tabs">{VIEWS.map(([k, label]) => <button key={k} aria-pressed={view === k} onClick={() => setView(k)}>{label}{data && data.counts[k] ? ` (${data.counts[k]})` : ""}</button>)}</div>
      <div className="brc-bar">
        <label style={{ flex: 1 }}>Quick add<input value={quick} placeholder="Type a task and press Enter" onChange={e => setQuick(e.target.value)} onKeyDown={e => e.key === "Enter" && addQuick()} /></label>
        <label>Search<input value={q} onChange={e => setQ(e.target.value)} /></label>
        <label>Priority<select value={pri} onChange={e => setPri(e.target.value)}><option value="">Any</option>{PRI.map(p => <option key={p}>{p}</option>)}</select></label>
        <label>Tag<select value={tag} onChange={e => setTag(e.target.value)}><option value="">Any</option>{(data?.tags || []).map(t => <option key={t}>{t}</option>)}</select></label>
      </div>
      {error && <div className="error" role="alert">{error}</div>}
      {edit && <Editor item={edit} onSave={b => void save(b)} onCancel={() => setEdit(null)} />}
      {sel.length > 0 && <div className="brc-bar"><strong>{sel.length} selected</strong>
        <button className="rbtn" onClick={() => void act(() => todos.bulk(sel, "done"))}>Mark done</button>
        <select aria-label="Set priority" value="" onChange={e => e.target.value && void act(() => todos.bulk(sel, "priority", e.target.value))}><option value="">Set priority…</option>{PRI.map(p => <option key={p}>{p}</option>)}</select>
        <button className="rbtn" onClick={() => { const d = prompt("New due date (YYYY-MM-DD)"); if (d) void act(() => todos.bulk(sel, "due", d)); }}>Change due date</button>
        <button className="rbtn" onClick={() => { if (confirm(`Delete ${sel.length} to-do(s)?`)) void act(() => todos.bulk(sel, "delete")); }}>Delete</button></div>}
      {items.length === 0 && data && <p className="muted">Nothing here. {view === "today" ? "Enjoy the clear day, or add a task above." : ""}</p>}
      {items.map(t => (
        <div className="brc-group" key={t.id} style={{ opacity: t.status === "Done" ? 0.6 : 1 }}>
          <header>
            <label><input type="checkbox" checked={sel.includes(t.id)} onChange={e => setSel(s => e.target.checked ? [...s, t.id] : s.filter(x => x !== t.id))} aria-label={`Select ${t.title}`} />{" "}
              <input type="checkbox" checked={t.status === "Done"} onChange={e => void act(() => todos.update(t.id, { status: e.target.checked ? "Done" : "Open" }))} aria-label={`Done: ${t.title}`} />{" "}
              <strong style={{ textDecoration: t.status === "Done" ? "line-through" : "none" }}>{t.title}</strong></label>
            <span><span className="brc-pill">{t.priority}</span>{" "}<span className={t.overdue ? "brc-bad" : "muted"}>{t.overdue ? "Overdue · " : ""}{day(t.due_date)}</span>{t.repeat && <span className="muted"> · repeats {t.repeat}</span>}</span>
          </header>
          {t.notes && <p className="muted">{t.notes}</p>}
          {t.progress[1] > 0 && <p className="muted">{t.progress[0]} of {t.progress[1]} steps done</p>}
          <p className="muted">{t.assigned_to && t.assigned_to !== t.created_by ? `Assigned to ${t.assigned_to} by ${t.created_by}. ` : ""}{t.tags.map(x => `#${x}`).join(" ")}{t.ref_doctype && <> · <a href={`#/app/${encodeURIComponent(t.ref_doctype)}/${encodeURIComponent(t.ref_name || "")}`}>{t.ref_doctype} {t.ref_name}</a></>}</p>
          <button className="rbtn" onClick={() => setEdit(t)}>Edit</button>{" "}
          <button className="rbtn" onClick={() => { if (confirm("Delete this to-do?")) void act(() => todos.remove(t.id)); }}>Delete</button>
        </div>
      ))}
    </div>
  );
}
