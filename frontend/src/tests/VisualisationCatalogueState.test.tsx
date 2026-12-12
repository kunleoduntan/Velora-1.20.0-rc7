import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import VisualisationCentre from "../components/VisualisationCentre";

describe("Visualisation page while the catalogue arrives", () => {
  it("says it is loading, not that the page is unavailable", () => {
    render(<VisualisationCentre catalogue="loading" />);
    expect(screen.getByRole("status").textContent).toContain("Loading the list of modules");
  });
  it("says the server did not answer, with a way to try again", () => {
    render(<VisualisationCentre catalogue="failed" />);
    expect(screen.getByRole("alert").textContent).toContain("did not return the list of modules");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
  it("keeps the old wording only when the catalogue loaded and the module is not in it", () => {
    render(<VisualisationCentre catalogue="ready" />);
    expect(screen.getByRole("status").textContent).toContain("unavailable");
  });
});
