import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api";
import PrintDesigner from "../components/PrintDesigner";

const format = { id: "f1", name: "Tax Invoice", doctype: "Invoice", template: "<p>{{ doc.name }}</p>", settings: {} };
const cat = { doctypes: ["Invoice"], page_sizes: ["A4", "Letter"], orientations: ["portrait", "landscape"], letterheads: [] };
const gallery = [{ id: "classic_invoice", title: "Classic invoice", description: "A classic layout", template: "<h1>{{ doc.name }}</h1>", settings: {} }];

function setup(preview: any = { ok: true, html: "<p>Hello</p>", source: "sample" }) {
  vi.spyOn(api, "printFormats").mockResolvedValue([format] as any);
  vi.spyOn(api, "printDesignerCatalogue").mockResolvedValue(cat as any);
  vi.spyOn(api, "printDesignerGallery").mockResolvedValue(gallery as any);
  vi.spyOn(api, "printLetterheads").mockResolvedValue([] as any);
  vi.spyOn(api, "meta").mockResolvedValue({ name: "Invoice", fields: [{ fieldname: "customer", label: "Customer", fieldtype: "Data" }] } as any);
  vi.spyOn(api, "list").mockResolvedValue([{ name: "INV-1" }] as any);
  const prev = vi.spyOn(api, "printDesignerPreview").mockResolvedValue(preview);
  const save = vi.spyOn(api, "savePrintFormat").mockResolvedValue({ id: "f1" } as any);
  return { prev, save };
}
afterEach(() => vi.restoreAllMocks());

describe("PrintDesigner", () => {
  it("opens a format, shows the server's live preview and saves edits", async () => {
    const { prev, save } = setup();
    render(<PrintDesigner />);
    fireEvent.click(await screen.findByRole("button", { name: /Tax Invoice/ }));
    expect(await screen.findByLabelText("HTML template")).toBeTruthy();
    await waitFor(() => expect(prev).toHaveBeenCalled(), { timeout: 3000 });
    expect((await screen.findByTitle("Print preview") as HTMLIFrameElement).getAttribute("sandbox")).toBe("");   // no script can run in the preview
    fireEvent.change(screen.getByLabelText("HTML template"), { target: { value: "<p>Changed</p>" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    expect(save.mock.calls[0][0]).toMatchObject({ id: "f1", doctype: "Invoice", template: "<p>Changed</p>" });
  });

  it("shows a template error with its line number beside the editor", async () => {
    setup({ ok: false, error: "Print template error on line 2: unexpected end", line: 2, source: "sample" });
    render(<PrintDesigner />);
    fireEvent.click(await screen.findByRole("button", { name: /Tax Invoice/ }));
    expect(await screen.findByText(/Line 2: Print template error/, undefined, { timeout: 3000 })).toBeTruthy();
  });

  it("starts a new format from a starter design", async () => {
    setup();
    render(<PrintDesigner />);
    fireEvent.click(await screen.findByRole("button", { name: "From a starter design" }));
    fireEvent.click(await screen.findByRole("button", { name: /Classic invoice/ }));
    expect(((await screen.findByLabelText("HTML template")) as HTMLTextAreaElement).value).toBe("<h1>{{ doc.name }}</h1>");
    expect((screen.getByLabelText("Format name") as HTMLInputElement).value).toBe("Classic invoice");
  });
});
