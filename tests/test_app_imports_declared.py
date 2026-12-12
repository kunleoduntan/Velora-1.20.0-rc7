"""A server installs apps from wheels with no network: any package an app imports at module level that is not declared would break every
company on it (this happened with `dateutil` in Treasury). Optional libraries must be imported inside the function that uses them."""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE = {"sqlalchemy", "fastapi", "uvicorn", "xlsxwriter", "cryptography", "packaging", "jinja2", "openpyxl", "tomli", "starlette", "pydantic", "anyio"}


def _module_level_imports(tree):
    for node in tree.body:                      # not inside try/def/if: those are guarded or lazy
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name.split(".")[0], node.lineno
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module.split(".")[0], node.lineno


def test_apps_import_only_declared_packages_at_module_level():
    own = {p.name for p in (ROOT / "apps").iterdir() if p.is_dir()} | {"velora", "frappe"}
    bad = []
    for src in [ROOT / "velora", ROOT / "velora_notify", *(ROOT / "apps").glob("*/*/")]:
        if not (src / "__init__.py").exists():
            continue
        for f in src.rglob("*.py"):
            if "tests" in f.parts or "build" in f.parts:
                continue
            for mod, line in _module_level_imports(ast.parse(f.read_text(encoding="utf-8"))):
                if mod in sys.stdlib_module_names or mod in CORE or mod in own or mod.startswith("velora") or mod == "__future__":
                    continue
                bad.append(f"{f.relative_to(ROOT)}:{line} imports {mod}")
    assert not bad, "undeclared third-party imports at module level:\n" + "\n".join(bad)


def test_treasury_add_months_matches_calendar_rules():
    from datetime import date
    from velora_erp.treasury.engine import add_months
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)
    assert add_months(date(2026, 3, 15), 12) == date(2027, 3, 15)
    assert add_months(date(2026, 3, 31), 0) == date(2026, 3, 31)
