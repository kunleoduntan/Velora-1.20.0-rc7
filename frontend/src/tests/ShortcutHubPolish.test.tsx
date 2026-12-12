import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import ShortcutHub from "../components/ShortcutHub";
import { getPins, togglePin } from "../shortcuts";
import { setAuthMode, setCompany, setProfile } from "../api";
const types = Array.from({length:42},(_,i)=>({name:`Ledger ${String(i).padStart(2,"0")}`,module:"Finance",app:"erp",is_submittable:false,can_create:i===0}));
afterEach(()=>{cleanup();localStorage.clear();setProfile(null);setCompany(null);setAuthMode("developer");});
describe("Compact shortcut directory",()=>{
  it("groups registers and limits rendered rows, searches globally and keeps new-tab routes",()=>{
    render(<ShortcutHub types={types}/>);
    expect(screen.queryByText("Ledger 00")).toBeNull();
    fireEvent.click(screen.getByRole("button",{name:/Finance 42 shortcuts/}));
    expect(screen.getAllByRole("listitem")).toHaveLength(18);
    expect(screen.getByTitle("Ledger 00").getAttribute("target")).toBeNull();
    expect(screen.getByTitle("New Ledger 00").getAttribute("target")).toBeNull();
    expect(screen.queryByTitle("New Ledger 01")).toBeNull();
    fireEvent.click(screen.getByLabelText("Next shortcuts"));
    expect(screen.getByText("Ledger 18")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search shortcuts"),{target:{value:"Ledger 41"}});
    expect(screen.getByText("Ledger 41")).toBeTruthy();
    expect(screen.queryByText("Ledger 18")).toBeNull();
  });
  it("isolates browser favourites by user and company",()=>{
    setAuthMode("password");setProfile({user:{email:"a@example.com",full_name:"A",is_platform_admin:false},companies:[],active_company:null});
    setCompany("A");togglePin("#/app/Customer");expect(getPins()).toEqual(["#/app/Customer"]);
    setCompany("B");expect(getPins()).toEqual([]);
    setCompany("A");expect(getPins()).toEqual(["#/app/Customer"]);
    setProfile({user:{email:"b@example.com",full_name:"B",is_platform_admin:false},companies:[],active_company:null});expect(getPins()).toEqual([]);
  });
});
