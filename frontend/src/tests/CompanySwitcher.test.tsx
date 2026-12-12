import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import CompanySwitcher from "../components/CompanySwitcher";

const companies = [
  { id: "A", name: "Alpha", tenant: "G", status: "active", roles: ["System Manager"] },
  { id: "B", name: "Beta", tenant: "G", status: "active", roles: ["System Manager"] },
  { id: "C", name: "Gamma", tenant: "G", status: "suspended", roles: [] },
];
afterEach(cleanup);

describe("Company switcher", () => {
  it("filters companies and reports rejected switches", async () => {
    const onSwitch = vi.fn().mockRejectedValue(new Error("Access denied"));
    render(<CompanySwitcher companies={companies as any} activeId="A" onSwitch={onSwitch} />);
    fireEvent.click(screen.getByText("Alpha"));
    expect(screen.queryByText("Gamma")).toBeNull();
    fireEvent.change(screen.getByLabelText("Search companies"), {target:{value:"Beta"}});
    expect(screen.queryByText("Gamma")).toBeNull();
    fireEvent.click(screen.getByText("Beta"));
    expect((await screen.findByRole("alert")).textContent).toContain("Access denied");
  });
  it("sets and clears a default company without switching", async () => {
    const onDefault = vi.fn(), onSwitch = vi.fn();
    const { rerender } = render(<CompanySwitcher companies={companies as any} activeId="A" onSwitch={onSwitch} onDefault={onDefault} />);
    fireEvent.click(screen.getByText("Alpha"));
    fireEvent.click(screen.getByLabelText("Make Beta the default company"));
    await waitFor(() => expect(onDefault).toHaveBeenCalledWith("B"));
    await waitFor(() => expect((screen.getByLabelText("Make Beta the default company") as HTMLButtonElement).disabled).toBe(false));
    expect(onSwitch).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("Make Gamma the default company")).toBeNull();       // a suspended company cannot be the default
    rerender(<CompanySwitcher companies={companies as any} activeId="A" defaultId="B" onSwitch={onSwitch} onDefault={onDefault} />);
    fireEvent.click(screen.getByLabelText("Clear default company Beta"));
    expect(onDefault).toHaveBeenLastCalledWith(null);
  });
});
