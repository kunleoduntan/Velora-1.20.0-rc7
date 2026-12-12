import { getCompany } from "./api";
import { hubShortcutHref } from "./hubs";

/** Shortcut links open in the same tab, like any ordinary link; a right-click (or Ctrl/Cmd-click) still opens a new tab, and the originating company stays selected. */
export const shortcutTarget = {} as const;
export function shortcutHref(href: string): string {
  return hubShortcutHref(href, getCompany(), window.location.href);
}
export function shortcutLink(href: string) {
  return { href: shortcutHref(href), ...shortcutTarget };
}
