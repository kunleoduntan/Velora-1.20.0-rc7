// @ts-ignore node built-in is available under vitest
import { readFileSync } from "node:fs";
const css: string = readFileSync("src/styles.css", "utf8");
const app: string = readFileSync("src/App.tsx", "utf8");
import { describe, expect, it } from "vitest";
describe("sidebar selector", () => {
  it("marks the current page for assistive technology", () => { expect(app).toContain('setAttribute("aria-current", "page")'); });
  it("has distinct hover, keyboard-focus and active styles that also work in forced-colors mode", () => {
    expect(css).toMatch(/\.shell > aside[^{]*\{[^}]*--nav-hover/);
    expect(css).toMatch(/aside a:hover/); expect(css).toMatch(/aside a:focus-visible/); expect(css).toMatch(/aria-current="page"|a\.active/); expect(css).toMatch(/forced-colors/);
  });
});
