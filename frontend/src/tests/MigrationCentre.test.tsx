import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import MigrationCentre from "../components/MigrationCentre";
import * as apiMod from "../api";

const cat = { samples_default: 5, samples_max: 20, apps: [
  { app: "velora_erp", title: "Velora Erp", masters: 2, total: 3, modules: [{ module: "Selling", doctypes: [
    { name: "Customer", kind: "master", columns: 12, required: 5, links: ["Customer Group"], curated: true, can_create: true },
    { name: "Customer Group", kind: "master", columns: 4, required: 2, links: [], curated: true, can_create: true },
    { name: "Sales Invoice", kind: "transaction", columns: 30, required: 6, links: ["Customer"], curated: false, can_create: true }] }] },
  { app: "carematrix", title: "Carematrix", masters: 1, total: 1, modules: [{ module: "Front Desk", doctypes: [{ name: "Patient", kind: "master", columns: 20, required: 4, links: [], curated: false, can_create: true }] }] }] };

describe("MigrationCentre", () => {
  beforeEach(() => { vi.restoreAllMocks(); });
  it("lists masters only, and downloads every master of an app with one click", async () => {
    vi.spyOn(apiMod.migrationCentre, "catalogue").mockResolvedValue(cat as never);
    const dl = vi.spyOn(apiMod.migrationCentre, "download").mockResolvedValue({ blob: new Blob(["x"]), filename: "starter.zip", files: 2, skipped: 0 });
    vi.spyOn(apiMod, "downloadBlob").mockImplementation(() => {});
    render(<MigrationCentre />);
    fireEvent.click(await screen.findByText("Download all 2 masters"));
    await waitFor(() => expect(dl).toHaveBeenCalledWith({ apps: ["velora_erp"], samples: 5, format: "xlsx", masters_only: true, standard_sets: true }));
    await screen.findByText(/starter.zip downloaded: 2 import files/);
  });
  it("downloads exactly the DocTypes chosen, with the chosen number of samples", async () => {
    vi.spyOn(apiMod.migrationCentre, "catalogue").mockResolvedValue(cat as never);
    const dl = vi.spyOn(apiMod.migrationCentre, "download").mockResolvedValue({ blob: new Blob(["x"]), filename: "s.zip", files: 1, skipped: 1 });
    vi.spyOn(apiMod, "downloadBlob").mockImplementation(() => {});
    render(<MigrationCentre />);
    fireEvent.click((await screen.findAllByText("Choose DocTypes"))[0]);
    expect(screen.queryByText("Sales Invoice")).toBeNull();                       // transactions stay hidden until asked for
    fireEvent.click(screen.getByLabelText(/^\s*Customer · ready-made/));
    fireEvent.change(screen.getByLabelText("Sample lines per file"), { target: { value: "3" } });
    fireEvent.click(screen.getByText("Download selected package"));
    await waitFor(() => expect(dl).toHaveBeenCalledWith({ doctypes: ["Customer"], samples: 3, format: "xlsx", masters_only: true, standard_sets: true }));
    await screen.findByText(/1 not included/);
  });
  it("filters by name and shows an error when the download is refused", async () => {
    vi.spyOn(apiMod.migrationCentre, "catalogue").mockResolvedValue(cat as never);
    vi.spyOn(apiMod.migrationCentre, "download").mockRejectedValue(new apiMod.ApiError(403, "PermissionDenied", "Only a System Manager can download migration packages"));
    render(<MigrationCentre />);
    fireEvent.change(await screen.findByLabelText("Find a DocType"), { target: { value: "patient" } });
    expect(screen.queryByText(/Velora Erp/)).toBeNull();
    fireEvent.click(screen.getByText("Download all 1 masters"));
    await screen.findByRole("alert");
    expect(screen.getByRole("alert").textContent).toContain("System Manager");
  });
});
