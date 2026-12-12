import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ReportSheet from "../components/ReportSheet";

const result: any = {
  title: "T", subtitle: "", company: "", currency: "", filters: [], summary: [], generated_at: "now",
  columns: [{ fieldname: "name", label: "Name", fieldtype: "Data" }, { fieldname: "on", label: "Date", fieldtype: "Date" }],
  rows: [{ type: "data", indent: 0, values: { name: "Alpha", on: "2026-03-09" } }, { type: "data", indent: 0, values: { name: "Beta", on: "2026-04-01" } }],
};

describe("ReportSheet", () => {
  it("shows dd/mm/yyyy and filters rows by what is typed", () => {
    render(<ReportSheet result={result} />);
    expect(screen.getByText("09/03/2026")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search report rows"), { target: { value: "bet" } });
    expect(screen.queryByText("Alpha")).toBeNull();
    expect(screen.getByText("Beta")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search report rows"), { target: { value: "01/04" } });
    expect(screen.getByText("Beta")).toBeTruthy();
  });
});

it("hides empty columns by default and lets a user restore them without losing zeros", () => {
  localStorage.clear();
  const extended = {...result, title:"Column picker",columns:[...result.columns,{fieldname:"blank",label:"Blank column",fieldtype:"Data"},{fieldname:"zero",label:"Zero column",fieldtype:"Int"}], rows:result.rows.map((r:any)=>({...r,values:{...r.values,blank:"  ",zero:0}}))};
  const view=render(<ReportSheet result={extended}/>);
  expect(screen.queryByRole("columnheader",{name:/Blank column/})).toBeNull();
  expect(screen.getByRole("columnheader",{name:/Zero column/})).toBeTruthy();
  fireEvent.click(screen.getByRole("button",{name:/Pick Columns/}));
  fireEvent.click(screen.getByRole("checkbox",{name:/Blank column/}));
  expect(screen.getByRole("columnheader",{name:/Blank column/})).toBeTruthy();
  view.unmount();render(<ReportSheet result={extended}/>);
  expect(screen.getByRole("columnheader",{name:/Blank column/})).toBeTruthy();
});
