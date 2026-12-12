import { describe, expect, it } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import { visibleHubs, hubShortcutHref } from "../hubs";
import AppHub from "../components/AppHub";
import type { AppHubDefinition } from "../api";
const definitions: AppHubDefinition[] = [{id:"ext-energyone-retail",app:"energyone",title:"Retail",blurb:"Retail operations",icon:"cart",color:"#123456",new_tab:true,groups:[{name:"Shifts",doctypes:["Meter Reading","Hidden"],reports:["Meter Summary"]}]}];
const types = [{name:"Meter Reading",app:"energyone",module:"EnergyOne",is_submittable:true,can_create:true}];
const reports = [{name:"Meter Summary",ref_doctype:"Meter Reading",module:"EnergyOne",description:"",type:"summary",can_export:true}];
describe("metadata hubs",()=>{
 it("uses permission catalogues and avoids duplicates",()=>{const h=visibleHubs(types,reports,definitions);const ext=h.filter(x=>x.hub.id==="ext-energyone-retail");expect(ext).toHaveLength(1);expect(ext[0].items.map(i=>i.label)).toEqual(["Meter Reading","Meter Summary"]);const keys=h.flatMap(x=>x.items.map(i=>i.key)).filter(k=>k.startsWith("doctype|")||k.startsWith("report|"));expect(new Set(keys).size).toBe(keys.length);expect(keys).not.toContain("doctype|Hidden");});
 it("opens internal document, report and create shortcuts in the same tab",()=>{render(<AppHub types={types} reports={reports} hubId={definitions[0].id} definitions={definitions}/>);for(const label of ["Meter Reading","Meter Summary","New Meter Reading"]) expect(screen.getByRole("link",{name:label}).getAttribute("target")).toBeNull();cleanup();});
 it("carries current company context",()=>{expect(hubShortcutHref("#/report/Meter%20Summary","COMP-2","https://erp.example/desk#/hub")).toBe("/desk?hub_company=COMP-2#/report/Meter%20Summary");});
});
