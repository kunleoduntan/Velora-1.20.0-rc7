import { useEffect, useRef, useState } from "react";
import { lookupContext } from "../api";
import { fetchedValues, clearedDependents } from "../fetchFrom";
import { gridFields } from "../gridConfig";
import type { Doc, Meta } from "../types";
import Dialog from "../ui/Dialog";
import FieldControl from "./FieldControl";

/** Every field of a row - including the ones the grid does not have room for. */
export default function RowEditDialog({ meta, childMetas, parentDoc, row, index, readOnly, onSave, onClose }: {
  meta: Meta; childMetas?: Record<string, Meta>; parentDoc?: Doc | null; row: Record<string, unknown>; index: number; readOnly?: boolean;
  onSave: (row: Record<string, unknown>) => void; onClose: () => void;
}) {
  const openingScope = useRef(lookupContext());
  const [draft, setDraft] = useState<Record<string, unknown>>(row);
  const [pending, setPending] = useState<Record<string, boolean>>({});
  const [error, setError] = useState("");
  const requestVersion = useRef<Record<string, number>>({});
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const update = (fieldname: string, value: unknown) => {
    if (readOnly) return;
    const scope = lookupContext();
    const cleared = clearedDependents(meta, fieldname);
    setDraft((current) => ({ ...current, ...cleared, [fieldname]: value }));
    if (Object.keys(cleared).length) { setError(""); setPending(cur => ({ ...cur, [fieldname]: true })); }
    const version = (requestVersion.current[fieldname] ?? 0) + 1;
    requestVersion.current[fieldname] = version;
    void fetchedValues(meta, fieldname, value).then((extra) => {
      if (!alive.current || requestVersion.current[fieldname] !== version) return;
      if (scope !== lookupContext()) { setPending(cur => ({ ...cur, [fieldname]: false })); setError("Company context changed. Close this editor and reopen the row."); return; }
      setPending(cur => ({ ...cur, [fieldname]: false }));
      if (value && Object.keys(cleared).length && !Object.keys(extra).length) setError("Linked details could not be fetched. Clear and reselect the record to retry.");
      if (!Object.keys(extra).length) return;
      setDraft((current) => current[fieldname] === value ? { ...current, ...extra } : current);
    });
  };
  return (
    <Dialog title={`${readOnly ? "Row" : "Edit row"} ${index + 1}`} onClose={onClose} wide footer={readOnly ? undefined : <>
      <button type="button" className="rbtn primary" disabled={Object.values(pending).some(Boolean)} onClick={() => { if (openingScope.current !== lookupContext()) { setError("Company context changed. Close this editor and reopen the row."); return; } onSave(draft); }}>{Object.values(pending).some(Boolean) ? "Fetching details…" : "Update"}</button>
    </>}>
      {error && <div className="error" role="alert">{error}</div>}
      <div className="row-form">
        {gridFields(meta).map((f) => (
          <div key={f.fieldname} className="row-form-field">
            <FieldControl field={f} value={draft[f.fieldname]} readOnly={readOnly || f.read_only} childMetas={childMetas} row={draft} parentDoc={parentDoc} onChange={(v) => update(f.fieldname, v)} />
          </div>
        ))}
      </div>
    </Dialog>
  );
}
