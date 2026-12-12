import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import VisualDirectory from "../components/VisualDirectory";
import DashboardChart from "../components/DashboardChart";

afterEach(cleanup);
describe("compact authorised visualisation directory",()=>{
  it("pages links and searches the entire authorised catalogue",()=>{
    const items=Array.from({length:30},(_,i)=>({name:`Register ${i+1}`}));
    render(<VisualDirectory items={items} label="registers" size={12} render={r=><a key={r.name} href={`#/app/${encodeURIComponent(r.name)}`} target="_blank">{r.name}</a>}/>);
    expect(screen.getAllByRole("link")).toHaveLength(12);
    fireEvent.click(screen.getByRole("button",{name:"Next registers"}));
    expect(screen.getByRole("link",{name:"Register 13"})).toBeTruthy();
    fireEvent.change(screen.getByRole("searchbox",{name:"Search registers"}),{target:{value:"Register 30"}});
    expect(screen.getAllByRole("link")).toHaveLength(1);
    expect(screen.getByRole("link",{name:"Register 30"}).getAttribute("target")).toBe("_blank");
  });
});
describe("dashboard chart rendering",()=>{
  it("renders a complete single-category pie",()=>{
    render(<DashboardChart data={[{value:"Open",count:4}]} kind="pie"/>);
    expect(screen.getByRole("img",{name:"pie chart"})).toBeTruthy();
    // The slice tooltip (<title>) and the visible legend both carry the label.
    expect(document.querySelector(".chart-legend")!.textContent).toContain("Open: 4");
    expect(document.querySelector("svg title")!.textContent).toBe("Open: 4");
  });
  it("keeps cross-source values separate and does not fabricate missing values",()=>{
    render(<DashboardChart data={[{label:"Open",sales:-3,purchase:0},{label:"Other",purchase:2}]} kind="pie"/>);
    expect(screen.getByText(/Showing separate bars instead/)).toBeTruthy();
    expect(screen.queryByRole("img",{name:"pie chart"})).toBeNull();
    expect(screen.getByText("Not available")).toBeTruthy();
    expect(screen.getByText("-3")).toBeTruthy();
    expect(screen.getByText("0")).toBeTruthy();
  });
});
