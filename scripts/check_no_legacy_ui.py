"""Fail the release if retired Frappe page assets reappear in active applications."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
PATTERN = re.compile(r"\b(?:window\.)?frappe\s*\.|/assets/frappe/|frappe-ui|frappe-charts|frappe-datatable", re.I)

def main():
    violations = []
    for p in (ROOT / "apps").rglob("*"):
        if not p.is_file() or any(x in p.parts for x in ("node_modules", "__pycache__", "build", ".git")):
            continue
        if p.name.endswith((".js", ".jsx", ".ts", ".tsx", ".js.txt", ".css", ".css.txt")) and PATTERN.search(p.read_text(encoding="utf-8")):
            violations.append(str(p.relative_to(ROOT)))
    for path in ("apps/energyone/docs/legacy-ui", "apps/velora_governance/velora_governance/page", "apps/velora_projectone/velora_projectone/projectone/page"):
        if (ROOT / path).exists():
            violations.append(path)
    if violations:
        raise SystemExit("Retired UI assets found: " + ", ".join(violations))
    print("PASS: no retired Frappe UI assets in active application sources")

if __name__ == "__main__":
    main()
