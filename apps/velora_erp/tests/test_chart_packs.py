"""Industry chart packs shipped by the specialised apps must be sound against the standard chart: no code collisions, parents that exist and share the
financial class, types that agree with their group. (Applying them is add-only and only from settings; see velora_erp.finance.chart_packs.)"""
import importlib
import json
from pathlib import Path

import pytest

from velora_erp.setup import DEFAULT_ACCOUNT_TYPES

S = json.loads((Path(__file__).resolve().parents[1] / "velora_erp" / "migration_samples.json").read_text(encoding="utf-8"))
GROUPS = {g["Group Code"]: g["Financial Class"] for g in S["Account Group"]}
ACCTS = {a["Account Code"]: a for a in S["Account"]}
TYPES = {t[0]: t[2] for t in DEFAULT_ACCOUNT_TYPES}
APPS = ["nexestate", "velora_schoolone", "velora_governmentone", "carematrix", "pmsone", "energyone", "velora_projectone"]


def packs():
    for app in APPS:
        try:
            hooks = importlib.import_module(f"{app}.hooks")
        except ModuleNotFoundError:
            continue
        root = Path(importlib.import_module(app).__file__).parent
        for rel in getattr(hooks, "erp_chart_packs", []):
            yield pytest.param(json.loads((root / rel).read_text(encoding="utf-8")), id=app)


@pytest.mark.parametrize("pack", list(packs()))
def test_pack_is_sound_against_the_standard_chart(pack):
    seen = {}
    for a in pack["accounts"]:
        c = a["code"]
        assert c not in ACCTS and c not in seen, f"{c} collides"
        assert len(c) == 5 and c.isdigit(), c
        assert a["group"] in GROUPS and a["type"] in TYPES, c
        assert TYPES[a["type"]] == GROUPS[a["group"]], f"{c}: type {a['type']} is {TYPES[a['type']]}, group {a['group']} is {GROUPS[a['group']]}"
        p = a["parent"]
        parent_class = GROUPS[ACCTS[p]["Account Group"]] if p in ACCTS else GROUPS[seen[p]["group"]]          # parent listed before its children
        assert parent_class == GROUPS[a["group"]], f"{c}: parent {p} has another financial class"
        assert p in ACCTS and ACCTS[p]["Is Group"] == 1 or (p in seen and seen[p]["is_group"]), f"{c}: parent {p} is not a group"
        seen[c] = a
    assert len({a["name"] for a in pack["accounts"]}) == len(pack["accounts"]), "duplicate account names"
