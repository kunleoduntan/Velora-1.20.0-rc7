import { describe, expect, it } from "vitest";
import { hubShortcutHref } from "../hubs";
import { matchesLinkReturn } from "../linkReturn";
import { buildHash, parseHash } from "../router";
describe("shortcut and linked creation routing", () => {
  it("preserves company and existing route filters when opening a shortcut", () => {
    expect(hubShortcutHref("#/report/Account%20Ledger?from=2026-01-01", "COMP-002", "https://example.test/desk#/hub")).toBe("/desk?hub_company=COMP-002#/report/Account%20Ledger?from=2026-01-01");
  });
  it("keeps the per-field return reference in the new form route", () => {
    expect(parseHash(buildHash("Customer", "new", {link_return:"first"})).query.link_return).toBe("first");
  });
  it("returns to only the matching, unchanged editable field", () => {
    const p = {ticket:"first", original:"OLD"};
    expect(matchesLinkReturn(p,{ticket:"first"},"OLD",false)).toBe(true);
    expect(matchesLinkReturn(p,{ticket:"other"},"OLD",false)).toBe(false);
    expect(matchesLinkReturn(p,{},"OLD",false)).toBe(false);
    expect(matchesLinkReturn(p,{ticket:"first"},"NEW",false)).toBe(false);
    expect(matchesLinkReturn(p,{ticket:"first"},"OLD",true)).toBe(false);
    expect(matchesLinkReturn(null,{ticket:"first"},"OLD",false)).toBe(false);
  });
});
