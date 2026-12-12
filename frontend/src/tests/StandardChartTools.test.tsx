import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return { ...real, standardChart: { status: vi.fn(), compare: vi.fn(), realign: vi.fn(), reset: vi.fn() } };
});
import { standardChart } from "../api";
import StandardChartTools from "../components/StandardChartTools";

describe("StandardChartTools", () => {
  it("renders nothing when the server refuses (not an administrator)", async () => {
    (standardChart.status as any).mockRejectedValue(new Error("403"));
    const { container } = render(<StandardChartTools />);
    await waitFor(() => expect(standardChart.status).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });
  it("shows the tools to an administrator and blocks reset once transactions are posted", async () => {
    (standardChart.status as any).mockResolvedValue({ has_accounts: true, has_postings: true, country: "NG" });
    render(<StandardChartTools />);
    expect(await screen.findByRole("button", { name: "Compare with standard" })).toBeTruthy();
    expect((screen.getByRole("radio", { name: /Overwrite with the standard/ }) as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByRole("radio", { name: /Align with the standard/ }) as HTMLInputElement).checked).toBe(true);
  });
  it("previews and applies an alignment, listing what will change, and can switch to add-missing-only", async () => {
    (standardChart.status as any).mockResolvedValue({ has_accounts: true, has_postings: false, country: "NG" });
    const rep = { applied: false, added: { "Account Group": 1 }, corrected: { Account: 2 }, protected: [], left_alone: { Account: 5 },
      details: { "Account Group": { missing: [{ key: "X", label: "Right-of-use assets" }], changed: [] }, Account: { missing: [], changed: [{ key: "1100", differences: { account_group: ["A", "B"] } }] } } };
    (standardChart.realign as any).mockResolvedValue(rep);
    render(<StandardChartTools />);
    fireEvent.click(await screen.findByRole("button", { name: "Preview changes" }));
    expect(await screen.findByText(/Add Account Group: Right-of-use assets/)).toBeTruthy();
    expect(screen.getByText(/Correct Account: 1100 \(account_group\)/)).toBeTruthy();
    expect(standardChart.realign).toHaveBeenLastCalledWith(false, "align");
    fireEvent.click(screen.getByRole("radio", { name: /Add what is missing only/ }));
    fireEvent.click(screen.getByRole("button", { name: "Preview changes" }));
    await waitFor(() => expect(standardChart.realign).toHaveBeenLastCalledWith(false, "add_missing"));
    (standardChart.realign as any).mockResolvedValue({ ...rep, applied: true, backup: "b.zip" });
    fireEvent.click(await screen.findByRole("button", { name: "Add the missing records" }));
    expect(await screen.findByText(/Done: added 1/)).toBeTruthy();
  });
});
