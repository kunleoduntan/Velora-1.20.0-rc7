import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return { ...real, chartPacks: { list: vi.fn(), preview: vi.fn(), apply: vi.fn() } };
});
import { chartPacks } from "../api";
import ChartPacks from "../components/ChartPacks";

const card = { id: "nexestate", app: "nexestate", title: "NexEstate - Estate and Property Management", description: "Rent accounts", accounts: 2, summary: { new: 2, exists: 0, conflict: 0, blocked: 0 }, complete: false };
const prev = { id: "nexestate", title: card.title, description: "", summary: card.summary, accounts: [
  { code: "71101", name: "Rental income", parent: "7000", type: "REVENUE", is_group: true, group: "REVENUE", status: "new" },
  { code: "71102", name: "Residential rent", parent: "71101", type: "REVENUE", is_group: false, group: "REVENUE", status: "new" }] };

describe("ChartPacks", () => {
  it("hides itself when the server refuses (not an administrator)", async () => {
    (chartPacks.list as any).mockRejectedValue(new Error("403"));
    const { container } = render(<ChartPacks />);
    await waitFor(() => expect(chartPacks.list).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });
  it("previews a pack and adds it only after the confirmation box is ticked", async () => {
    (chartPacks.list as any).mockResolvedValue({ packs: [card], has_chart: true });
    (chartPacks.preview as any).mockResolvedValue(prev);
    (chartPacks.apply as any).mockResolvedValue({ id: "nexestate", created: 2, failed: [], after: { new: 0, exists: 2, conflict: 0, blocked: 0 } });
    render(<ChartPacks />);
    fireEvent.click(await screen.findByRole("button", { name: "Preview" }));
    expect(await screen.findByText("Rental income")).toBeTruthy();
    const add = screen.getByRole("button", { name: /Add 2 accounts to my chart/ }) as HTMLButtonElement;
    expect(add.disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(add.disabled).toBe(false);
    fireEvent.click(add);
    expect(await screen.findByText(/Added 2 accounts/)).toBeTruthy();
    expect(chartPacks.apply).toHaveBeenCalledWith("nexestate");
  });
  it("tells the administrator to load the standard chart first when there is none", async () => {
    (chartPacks.list as any).mockResolvedValue({ packs: [card], has_chart: false });
    render(<ChartPacks />);
    expect(await screen.findByText(/Load the standard chart of accounts first/)).toBeTruthy();
  });
});
