"""The standard IFRS chart of accounts shipped as the Migration Package Centre's starter set must be internally sound."""
import json
import random
import re
from pathlib import Path

from velora_erp.setup import DEFAULT_ACCOUNT_TYPES

S = json.loads((Path(__file__).resolve().parents[1] / "velora_erp" / "migration_samples.json").read_text(encoding="utf-8"))
GROUPS = {g["Group Code"]: g for g in S["Account Group"]}
ACCTS = {a["Account Code"]: a for a in S["Account"]}
ROWS = {r["Row Code"]: r for r in S["Financial Statement Row"]}
TYPES = {t[0]: t for t in DEFAULT_ACCOUNT_TYPES}
OCI = {"OTHER COMPREHENSIVE INCOME", "ITEMS NOT RECLASSIFIED TO P&L", "ITEMS RECLASSIFIED TO P&L"}


def test_every_account_has_a_valid_group_type_and_parent():
    assert len(ACCTS) == len(S["Account"]) and len(ACCTS) >= 296 and len(GROUPS) >= 53                                       # codes are unique; none of your 296 was dropped
    for c, a in ACCTS.items():
        g, t = GROUPS[a["Account Group"]], TYPES[a["Account Type"]]
        assert t[2] == g["Financial Class"], f"{c}: type {t[0]} is {t[2]}, group {g['Group Code']} is {g['Financial Class']}"
        if a["Parent Account"]:
            p = ACCTS[a["Parent Account"]]
            assert p["Is Group"] == 1, f"{c}: parent {p['Account Code']} is not a group"
            assert GROUPS[p["Account Group"]]["Financial Class"] == g["Financial Class"], f"{c}: parent has another financial class"
        if a["Control Account"]:
            assert t[5] == 1 and a["Control Account Purpose"], c
    codes = list(ACCTS)                                                                                 # a parent is always listed before its children (import order)
    assert all(not a["Parent Account"] or codes.index(a["Parent Account"]) < codes.index(c) for c, a in ACCTS.items())


def test_the_numbering_keeps_your_arrangement():
    for c, a in ACCTS.items():
        cls = GROUPS[a["Account Group"]]["Financial Class"]
        lead = c[0]
        assert {"1": "Asset", "2": "Asset", "3": "Equity", "4": "Liability", "5": "Liability", "7": "Income", "8": "Expense"}.get(lead) == cls or c in ("7500", "7501", "7502", "7520", "7579", "7580", "7599", "7700", "7702", "7703", "7704", "7705"), c


def test_group_codes_fit_the_30_character_limit():
    assert not [c for c in GROUPS if len(c) > 30]


def test_groups_nest_inside_their_own_financial_class():
    for g in GROUPS.values():
        if g["Parent Group"]:
            assert GROUPS[g["Parent Group"]]["Financial Class"] == g["Financial Class"] and GROUPS[g["Parent Group"]]["Can Contain Subgroups"] == 1


def test_every_posting_account_reaches_exactly_one_balance_sheet_or_profit_and_loss_line():
    maps = {}
    for m in S["Account Statement Mapping"]:
        r = ROWS[m["Financial Statement Row"]]
        assert r["Row Type"] == "Account Summary", m["Mapping Code"]
        maps.setdefault((m["Account Group"], r["Statement"]), []).append(m)
    for key, ms in maps.items():
        assert len(ms) == 1, key
    for c, a in ACCTS.items():
        if a["Is Group"]:
            continue
        cls = GROUPS[a["Account Group"]]["Financial Class"]
        stmt = "Statement of Financial Position" if cls in ("Asset", "Liability", "Equity") else ("Statement of Comprehensive Income" if a["Account Group"] in OCI else "Statement of Profit or Loss")
        assert (a["Account Group"], stmt) in maps, f"{c} ({a['Account Group']}) has no {stmt} line"


def _evaluate(balances):
    """Print the SOFP and SOPL the way a report would: sum ledger balances (debit - credit) per mapped group, apply the row sign, then run the formulas."""
    by_row = {}
    for m in S["Account Statement Mapping"]:
        if m["Mapping Code"].startswith("SOCE"):
            continue
        by_row.setdefault(m["Financial Statement Row"], []).append(m["Account Group"])
    val = {}

    def get(code):
        if code in val:
            return val[code]
        r = ROWS[code]
        if r["Row Type"] == "Account Summary":
            tot = sum(b for a, b in balances.items() if ACCTS[a]["Account Group"] in by_row.get(code, []))
            val[code] = tot * r["Sign Multiplier"]
        elif r["Row Type"] == "Formula":
            val[code] = eval(re.sub(r"\[(\w+)\]", lambda m: repr(get(m.group(1))), r["Formula"])) * r["Sign Multiplier"]
        else:
            val[code] = 0
        return val[code]
    return get


def test_the_statements_add_up_whatever_the_trial_balance_is():
    rnd = random.Random(7)
    posting = [c for c, a in ACCTS.items() if not a["Is Group"]]
    for _ in range(20):
        bal = {c: round(rnd.uniform(-5000, 5000), 2) for c in posting}
        bal[posting[0]] -= sum(bal.values())                                                              # a trial balance always sums to zero
        get = _evaluate(bal)
        assert abs(get("SFP_TA") - get("SFP_TEL")) < 0.01, "balance sheet does not balance"
        assert abs(get("SPL_PAT") - (-sum(b for c, b in bal.items() if GROUPS[ACCTS[c]["Account Group"]]["Financial Class"] in ("Income", "Expense") and ACCTS[c]["Account Group"] not in OCI))) < 0.01
        assert abs(get("SPL_GP") - (get("SPL_REV") - get("SPL_COS"))) < 0.01


def test_formulas_only_name_rows_that_exist_and_sections_hold_rows():
    for r in ROWS.values():
        for ref in re.findall(r"\[(\w+)\]", r["Formula"]):
            assert ref in ROWS, (r["Row Code"], ref)
        if r["Parent Row"]:
            assert ROWS[r["Parent Row"]]["Can Contain Child Rows"] == 1 and ROWS[r["Parent Row"]]["Statement"] == r["Statement"] or ROWS[r["Parent Row"]]["Row Type"] == "Section"
        assert r["Sign Multiplier"] in (-1, 1)


def test_the_package_delivers_the_standard_set_whole_and_it_loads_into_a_new_company(tmp_path):
    import io
    import zipfile

    import velora
    from velora import dataimport as di
    from velora import get_list
    from velora import migration_centre as mc
    from velora.permissions import Session, session_as
    velora.init(velora.configure(db_url=f"sqlite:///{tmp_path / 'c.db'}", apps=["velora_erp", "velora_projectone"], developer_mode=True))
    try:
        velora.migrate()
        from velora_erp import setup
        setup.ensure_currencies(); setup.ensure_account_types()
        with session_as(Session("Administrator", frozenset({"System Manager"}))):
            data, _n, man = mc.build_package(apps=["velora_erp"])
            files = {f["doctype"]: f for f in man["files"]}
            assert "Account Type" not in files                                                               # built in, never imported
            assert files["Account"]["sample_lines"] == len(ACCTS) and files["Account"]["standard_set"]
            five = mc.build_package(apps=["velora_erp"], standard_sets=False)[2]
            assert next(f for f in five["files"] if f["doctype"] == "Account")["sample_lines"] == 5
            z = zipfile.ZipFile(io.BytesIO(data))
            for dt in ("Account Group", "Account", "Financial Statement Row", "Account Statement Mapping"):
                rep = di.import_file(dt, z.read(files[dt]["file"]), files[dt]["file"], di.Options(mode="insert"), log=False)
                r = rep.to_dict() if hasattr(rep, "to_dict") else rep.__dict__
                assert r["failed"] == 0, (dt, (r.get("failed_rows") or [None])[0])
            assert len(get_list("Account", fields=["name"], limit=1000, ignore_permissions=True)) == len(ACCTS)
    finally:
        velora.shutdown()


def test_every_group_from_the_customers_own_list_is_present_with_a_sound_class():
    theirs = ["REVENUE", "COST OF SALES", "ADMINISTRATIVE EXPENSES", "FINANCE CHARGES", "OTHER INCOME", "EMPLOYEES BENEFIT EXPENSES", "PROPERTY, PLANT AND EQUIPMENT", "INVESTMENTS",
              "INVESTMENT IN PROPERTIES", "INTANGIBLE ASSETS", "INVENTORIES", "TRADE & OTHER RECEIVABLES", "CASH AND CASH EQUIVALENT", "SHORT-TERM FINANCIAL ASSETS", "OTHER RECEIVABLES",
              "SHARE CAPITAL", "RETAINED EARNINGS", "REVALUATION RESERVES", "OTHER RESERVES", "DEFERRED TAX ASSETS", "LONG-TERM LIABILITIES", "TRADE & OTHER PAYABLES", "BORROWINGS",
              "TAX LIABILITIES", "FINANCE LEASE", "INTERCOMPANY", "OTHER ACCRUED EXPENSES", "CURRENT TAX ASSETS", "RIGHT-OF-USE ASSETS", "GOODWILL", "ASSETS HELD FOR SALE",
              "INVESTMENT IN SUBSIDIARIES", "INVESTMENT PROPERTY", "OTHER NON-CURRENT ASSETS", "OTHER CURRENT ASSETS", "CONTRACT ASSETS", "SHARE PREMIUM", "REVALUATION SURPLUS",
              "NON-CONTROLLING INTERESTS", "CURRENT TAX LIABILITIES", "CONTRACT LIABILITIES", "CURRENT PORTION OF BORROWINGS", "LEASE LIABILITIES (CURRENT)", "PROVISIONS",
              "EMPLOYEE BENEFIT OBLIGATIONS", "DEFERRED TAX LIABILITIES", "PROVISIONS (NON-CURRENT)", "FINANCE INCOME", "OTHER COMPREHENSIVE INCOME", "ITEMS NOT RECLASSIFIED TO P&L",
              "ITEMS RECLASSIFIED TO P&L", "IMPAIRMENT LOSSES", "INCOME TAX EXPENSE"]
    theirs = [c.replace("INVESTMENT IN PROPERTIES", "INVESTMENT IN PROPERTIES") for c in theirs]
    assert not [c for c in theirs if c not in GROUPS], [c for c in theirs if c not in GROUPS]
    wanted = {"OTHER INCOME": "Income", "SHARE PREMIUM": "Equity", "REVALUATION SURPLUS": "Equity", "NON-CONTROLLING INTERESTS": "Equity", "OTHER ACCRUED EXPENSES": "Liability"}
    for c, cls in wanted.items():                                                                          # five classes in the export were wrong
        assert GROUPS[c]["Financial Class"] == cls, c
