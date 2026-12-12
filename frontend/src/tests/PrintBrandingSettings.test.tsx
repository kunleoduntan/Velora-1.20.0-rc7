import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return { ...real, printBranding: { get: vi.fn(), save: vi.fn() } };
});
import { printBranding } from "../api";
import PrintBrandingSettings from "../components/PrintBrandingSettings";

const b = { company_name: "", legal_name: "", address: "", phone: "", email: "", website: "", tax_id: "", registration_no: "", tagline: "", logo_url: "", primary_color: "", accent_color: "", font: "sans", header_style: "classic", show_logo: true, show_footer: true, footer_text: "", watermark_text: "" };
const state = (can: boolean) => ({ branding: b, effective: { ...b, company_name: "Acme", primary: "#1f4e79", accent: "#7ba1c4", soft: "#e8eef4" }, can_edit: can, fonts: ["sans", "serif", "mono"], header_styles: ["classic", "band", "minimal"] });

describe("PrintBrandingSettings", () => {
  it("shows a live preview with the effective company name and saves what was typed", async () => {
    (printBranding.get as any).mockResolvedValue(state(true));
    (printBranding.save as any).mockResolvedValue({ saved: true, branding: b });
    render(<PrintBrandingSettings />);
    expect(await screen.findByLabelText("Letterhead preview")).toBeTruthy();
    expect(screen.getByLabelText("Letterhead preview").textContent).toContain("Acme");
    fireEvent.change(screen.getByLabelText("Company name"), { target: { value: "Value Impacts" } });
    expect(screen.getByLabelText("Letterhead preview").textContent).toContain("Value Impacts");
    fireEvent.click(screen.getByRole("radio", { name: /Colour band/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save letterhead" }));
    await waitFor(() => expect(printBranding.save).toHaveBeenCalled());
    expect((printBranding.save as any).mock.calls[0][0]).toMatchObject({ company_name: "Value Impacts", header_style: "band" });
    expect(await screen.findByText(/Every invoice, receipt, letter and PDF now uses this letterhead/)).toBeTruthy();
  });
  it("is read-only for someone who cannot edit", async () => {
    (printBranding.get as any).mockResolvedValue(state(false));
    render(<PrintBrandingSettings />);
    expect((await screen.findByRole("button", { name: "Save letterhead" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
