import { downloadBlob } from "./api";

const cell = (v: unknown) => {
  let t = v == null ? "" : String(v);
  if (/^[=+\-@\t\r]/.test(t)) t = "'" + t;                      // a spreadsheet must never treat a value as a formula
  return /[",\n\r]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
};

/** The rows as CSV text (with a byte-order mark so Excel reads the characters correctly). */
export function toCsv(headings: string[], rows: Array<Array<unknown>>): string {
  return "﻿" + [headings, ...rows].map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n";
}

export function downloadCsv(filename: string, headings: string[], rows: Array<Array<unknown>>) {
  downloadBlob(new Blob([toCsv(headings, rows)], { type: "text/csv;charset=utf-8" }), filename);
}
