import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Progress from "../components/Progress";
describe("Progress", () => {
  it("is announced as a busy progress bar, indeterminate by default", () => {
    render(<Progress label="Checking every row." />);
    const bar = screen.getByRole("progressbar", { name: "Checking every row." });
    expect(bar.getAttribute("aria-busy")).toBe("true"); expect(bar.hasAttribute("aria-valuenow")).toBe(false);
  });
  it("shows a known value and the current step", () => {
    render(<Progress label="Importing" value={40} steps={["Validate", "Write"]} step={1} />);
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("40"); expect(screen.getByText(/step 2 of 2: Write/)).toBeTruthy();
  });
});
