"""The patient health folio as a readable, printable page: GET /api/carematrix/folio/<patient>/page.

The data comes from `utils.folio.get_folio`, which decides whether the caller may open the folio at all (treating relationship, custodian role or a granted reason),
hides Sensitive entries without a Sensitive grant, and writes the access log. This module only draws what it is given, and escapes everything."""
from __future__ import annotations

from html import escape

CSS = ("body{font-family:Arial,sans-serif;font-size:13px;color:#111;max-width:900px;margin:24px auto;padding:0 16px}h1{font-size:20px;margin:0}h2{font-size:15px;margin:22px 0 6px;border-bottom:1px solid #ccc;padding-bottom:3px}"
       ".meta{color:#555}.ev{border-left:3px solid #2563eb;padding:4px 10px;margin:8px 0}.ev.s{border-color:#9d174d;background:#fdf2f8}.t{font-weight:700}.d{color:#555;font-size:12px}"
       "table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ddd;padding:4px;text-align:left}.note{background:#fffbeb;border-left:4px solid #b45309;padding:6px 10px}"
       "@media print{.noprint{display:none}body{margin:0}}")


def _e(v):
    return escape("" if v is None else str(v))


def render(folio: dict, patient_name: str, patient: str) -> str:
    out = [f"<!doctype html><meta charset=utf-8><title>Health folio {_e(patient)}</title><style>{CSS}</style><body>",
           f"<h1>Health folio: {_e(patient_name)}</h1><div class=meta>{_e(patient)} · opened on the basis of: {_e(folio.get('access'))} · {_e(folio.get('total'))} entries</div>"]
    if folio.get("hidden_sensitive"):
        out.append(f"<p class=note>{_e(folio['hidden_sensitive'])} sensitive entr{'y is' if folio['hidden_sensitive'] == 1 else 'ies are'} withheld. A Sensitive grant is needed to see them.</p>")
    out.append("<h2>Problems</h2>")
    probs = folio.get("problems") or []
    out.append("<table><tr><th>Diagnosis</th><th>Code</th><th>Status</th><th>Since</th><th>By</th></tr>" + "".join(
        f"<tr><td>{_e(p.get('diagnosis'))}{' (chronic)' if p.get('chronic') else ''}</td><td>{_e(p.get('code'))}</td><td>{_e(p.get('status'))}</td><td>{_e(p.get('since'))}</td><td>{_e(p.get('by'))}</td></tr>" for p in probs)
        + "</table>" if probs else "<p class=meta>None on record.</p>")
    meds = folio.get("medications") or []
    out.append("<h2>Medicines</h2>")
    out.append("<table><tr><th>Medicine</th><th>Dose</th><th>Frequency</th><th>From</th><th>To</th><th></th></tr>" + "".join(
        f"<tr><td>{_e(m.get('medication'))}</td><td>{_e(m.get('dosage'))}</td><td>{_e(m.get('frequency'))}</td><td>{_e(m.get('start'))}</td><td>{_e(m.get('end') if m.get('duration_known') else 'not stated')}</td><td>{'active' if m.get('active') else ''}</td></tr>" for m in meds)
        + "</table>" if meds else "<p class=meta>None on record.</p>")
    recs = folio.get("recommendations") or []
    if recs:
        out.append("<h2>Recommendations</h2>" + "".join(f"<div class=ev><div class=t>{_e(r.get('title'))}</div><div class=d>{_e(r.get('event_datetime'))} · {_e(r.get('practitioner_name'))}</div><div>{_e(r.get('summary'))}</div></div>" for r in recs))
    out.append("<h2>Timeline</h2>")
    for e in folio.get("events") or []:
        out.append(f"<div class='ev{' s' if e.get('sensitivity') == 'Sensitive' else ''}'><div class=t>{_e(e.get('title'))}</div>"
                   f"<div class=d>{_e(e.get('event_datetime'))} · {_e(e.get('event_type'))} · {_e(e.get('practitioner_name'))}{' · SENSITIVE' if e.get('sensitivity') == 'Sensitive' else ''}</div><div>{_e(e.get('summary'))}</div></div>")
    out.append("<p class='meta noprint'>Opening this page is recorded in the folio access log.</p></body>")
    return "".join(out)
