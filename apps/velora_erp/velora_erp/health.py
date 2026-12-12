"""Finance checks added to System Health (see velora/health.py)."""
from velora import health as h


def checks():
    out = []
    try:
        from velora_erp.finance import posting_integrity
        problems = posting_integrity.audit()
        out.append(h.result("posting_integrity", "Ledger postings agree with their documents", "error" if problems else "ok",
                            f"{len(problems)} posting problem(s) found." if problems else "Every posting batch matches its source document and balances.", area="Finance",
                            items=[str(p)[:240] for p in problems[:50]], fix="Open the listed document; a cancelled or missing source with an active posting needs a reversing entry from Finance." if problems else ""))
    except Exception as exc:
        out.append(h.result("posting_integrity", "Ledger postings agree with their documents", "warning", f"Could not be audited: {exc}", area="Finance"))
    from velora import merge
    found = []
    for dt in ("Customer", "Supplier", "Account", "Item"):
        try:
            n = merge.find_duplicates(dt, fuzzy=False)["total_groups"]
        except Exception:
            continue
        if n:
            found.append(f"{dt}: {n} group(s) look like duplicates")
    out.append(h.result("duplicate_masters", "No duplicate customers, suppliers, accounts or items", "warning" if found else "ok",
                        "Possible duplicates were found." if found else "No obvious duplicates.", area="Finance", items=found,
                        fix="Open Merge Records, review each group and merge the ones that are the same." if found else ""))
    return out
