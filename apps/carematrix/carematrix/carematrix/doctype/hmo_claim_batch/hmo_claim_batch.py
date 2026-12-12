# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""HMO Claim Batch: the claims for one HMO and period, checked, submitted, vetted and paid together.

Draft -> Validated -> Submitted -> Acknowledged -> Under Vetting -> Partially Paid / Paid -> Closed.
Before a batch goes out every claim is checked (diagnosis code, approval codes and their validity, verification, filing deadline, duplicates, tariff). Some problems can never be
overridden; others can be, with a reason and a second person's approval. The batch's status and totals follow its claims, which are paid through an HMO Remittance."""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, getdate, get_datetime, now_datetime, nowdate, strip_html

from carematrix.utils import billing, hmo
from carematrix.utils import billing_math as bm
from carematrix.utils import hmo_claims as hc

EDITABLE = ("Draft", "Validated")


class HMOClaimBatch(Document):
    def validate(self):
        if getdate(self.period_to) < getdate(self.period_from):
            host.throw(_("The period cannot end before it starts."))
        before = self.get_doc_before_save() if not self.is_new() else None
        if before and before.status not in EDITABLE and {r.insurance_claim for r in self.claims or []} != {r.insurance_claim for r in before.claims or []}:
            host.throw(_("The claims in a batch cannot be changed once it has been submitted."))
        seen = set()
        for r in self.claims or []:
            if r.insurance_claim in seen:
                host.throw(_("Claim {0} is in this batch twice.").format(r.insurance_claim))
            seen.add(r.insurance_claim)
        self.apply_totals()
        self.status = self.status or "Draft"

    def apply_totals(self):
        self.claims_count = len(self.claims or [])
        for k, v in hc.batch_totals([{"claim_amount": r.claim_amount, "vetted_amount": r.vetted_amount, "paid_amount": r.paid_amount, "decided": r.item_status in ("Approved", "Partially Approved", "Denied", "Paid"),
                "written_off": 0, "wht": 0} for r in self.claims or []]).items():
            self.set(k, v)

    def _only(self, *states):
        if self.status not in states:
            host.throw(_("This batch is {0}; that is only possible when it is {1}.").format(self.status, " or ".join(states)))

    # ---- building the batch ---------------------------------------------------------------------------------
    @host.whitelist()
    def collect_claims(self):
        """Add every claim for this HMO in the period that is ready to file and not already in a batch."""
        self.check_permission("write")
        self._only(*EDITABLE)
        have = {r.insurance_claim for r in self.claims or []}
        added = 0
        for c in host.get_all("Insurance Claim", filters={"insurance_company": self.hmo, "claim_status": "Draft", "claim_date": ["between", [self.period_from, self.period_to]], "claim_batch": ["is", "not set"]},
                fields=["name", "patient", "patient_invoice", "total_billed_amount", "primary_diagnosis_code"]):
            if c.name in have:
                continue
            codes = sorted({i.authorization_code for i in host.get_all("Insurance Claim Item", filters={"parent": c.name, "parenttype": "Insurance Claim"}, fields=["authorization_code"]) if i.authorization_code})
            self.append("claims", {"insurance_claim": c.name, "patient": c.patient, "patient_invoice": c.patient_invoice, "claim_amount": c.total_billed_amount, "diagnosis_code": c.primary_diagnosis_code,
                "authorization_codes": ", ".join(codes), "item_status": "Included"})
            added += 1
        self.status = "Draft"
        self.save()
        return {"added": added}

    @host.whitelist()
    def withdraw_claim(self, claim, reason):
        """Take a claim out of the batch before it is submitted."""
        self.check_permission("write")
        self._only(*EDITABLE)
        if not strip_html(reason or "").strip():
            host.throw(_("Say why the claim is being withdrawn from the batch."))
        self.claims = [r for r in self.claims if r.insurance_claim != claim]
        self.status = "Draft"
        self.save()

    # ---- the checks ------------------------------------------------------------------------------------------
    def _context(self, row, duplicates):
        c = host.get_doc("Insurance Claim", row.insurance_claim)
        insurer = host.db.get_value("Healthcare Insurance Company", self.hmo, ["authorization_required", "verification_required"], as_dict=True) or host._dict()
        items = [{"authorization_code": i.authorization_code, "service_date": i.service_date} for i in c.claim_items or []]
        codes = {i["authorization_code"] for i in items if i["authorization_code"]}
        auths = {a.approval_code: dict(a) for a in host.get_all("HMO Authorization", filters={"approval_code": ["in", sorted(codes) or [""]], "hmo": self.hmo}, fields=["approval_code", "valid_from", "valid_to", "status"])}
        first = min((getdate(i["service_date"]) for i in items if i["service_date"]), default=getdate(c.claim_date))
        verified = None
        if cint(insurer.verification_required):
            verified = bool(host.db.exists("HMO Verification", {"patient": c.patient, "health_insurance_policy": c.health_insurance_policy, "result": ["in", list(hmo.GOOD_RESULTS)],
                "verification_datetime": ["<", f"{first} 23:59:59"], "valid_until": [">=", f"{first} 00:00:00"]}))
        return {"hmo": c.insurance_company, "status": c.claim_status, "diagnosis_code": c.primary_diagnosis_code, "policy_number": c.insurance_policy, "total": c.total_billed_amount, "filing_deadline": c.filing_deadline,
            "in_batch": c.claim_batch if (c.claim_batch and c.claim_batch != self.name) else None, "duplicate_of": c.patient_invoice if duplicates.get(c.patient_invoice, 0) > 1 else None,
            "authorization_required": cint(insurer.authorization_required), "verified": verified, "items": items, "tariff_mismatches": self._tariff_mismatches(c)}, auths

    def _tariff_mismatches(self, claim):
        out = []
        for r in host.get_all("Patient Invoice Item", filters={"parent": claim.patient_invoice, "parenttype": "Patient Invoice", "insurance_amount": [">", 0]}, fields=["item_name", "kind", "item_key", "rate", "service_date", "discount_percentage"]):
            if not r.item_key or flt(r.discount_percentage):
                continue
            expected, _src = billing.price_for(r.kind, r.item_key, self.hmo, r.service_date)
            if expected > 0 and abs(flt(r.rate) - expected) / expected > 0.01:
                out.append(f"{r.item_name}: charged {flt(r.rate):g}, the HMO's price list says {expected:g}")
        return out

    @host.whitelist()
    def validate_batch(self):
        """Check every claim and record what is wrong with each. The batch becomes Validated only when nothing blocks."""
        self.check_permission("write")
        self._only(*EDITABLE)
        if not self.claims:
            host.throw(_("Collect the claims first."))
        invoices = [r.patient_invoice for r in self.claims]
        duplicates = {i: invoices.count(i) for i in invoices}
        blocking = warns = 0
        lines = []
        for r in self.claims:
            ctx, auths = self._context(r, duplicates)
            issues = hc.claim_issues(ctx, nowdate(), self.hmo, auths)
            b, w_, hard = hc.summarize(issues)
            r.issues, r.blocking, r.hard_block = "\n".join(f"{'BLOCKS: ' if i['sev'] != 'warn' else ''}{i['text']}" for i in issues) or None, 1 if b else 0, 1 if hard else 0
            blocking, warns = blocking + b, warns + w_
            if b:
                lines.append(f"{r.insurance_claim}: {b} problem(s)")
        self.blocking_issues, self.warnings = blocking, warns
        self.validation_summary = "\n".join(lines) or _("No problems found.")
        self.status = "Validated" if not blocking else "Draft"
        self.save()
        return {"blocking": blocking, "warnings": warns, "status": self.status}

    # ---- going out and coming back ----------------------------------------------------------------------------
    def _overridden(self, r):
        return (len(strip_html(r.override_reason or "").strip()) >= 10 and r.override_by and r.override_by not in (self.owner, host.session.user) and policy.can("verification.override", r.override_by))

    @host.whitelist()
    def submit_batch(self, method="Portal"):
        self.check_permission("write")
        self._only("Validated")
        self.validate_batch()  # the claims may have changed since they were checked
        stuck = []
        for r in self.claims:
            if r.hard_block:
                stuck.append(f"{r.insurance_claim} (cannot be overridden)")
            elif r.blocking and not self._overridden(r):
                stuck.append(f"{r.insurance_claim} (needs a reason and a second person's approval)")
        if stuck:
            host.throw(_("These claims cannot go out yet: {0}.").format("; ".join(stuck)))
        for r in self.claims:
            claim = host.get_doc("Insurance Claim", r.insurance_claim)
            late = r.override_reason if "filing deadline" in (r.issues or "") else None
            claim.submit_claim(method, late_filing_reason=late)
            host.db.set_value("Insurance Claim", claim.name, "claim_batch", self.name, update_modified=False)
        self.db_set({"status": "Submitted", "submitted_on": now_datetime(), "submitted_by": host.session.user, "submission_method": method})
        self.refresh_from_claims()
        return {"status": "Submitted", "claims": len(self.claims)}

    @host.whitelist()
    def record_acknowledgement(self, reference):
        self.check_permission("write")
        self._only("Submitted")
        if not (reference or "").strip():
            host.throw(_("Enter the HMO's acknowledgement reference."))
        for r in self.claims:
            host.get_doc("Insurance Claim", r.insurance_claim).acknowledge(reference)
        self.db_set({"acknowledgement_ref": reference, "acknowledgement_date": nowdate()})
        self.refresh_from_claims()

    @host.whitelist()
    def record_vetting(self, results):
        """The HMO's vetting: for each claim, what it approved, why it refused any of it, or a query. results: [{"claim", "vetted_amount", "denial_reason_link", "reason", "query_note"}]."""
        self.check_permission("write")
        self._only("Submitted", "Acknowledged", "Under Vetting", "Partially Paid")
        rows = {r.insurance_claim: r for r in self.claims}
        for res in (host.parse_json(results) if isinstance(results, str) else results or []):
            row = rows.get(res.get("claim"))
            if not row:
                host.throw(_("{0} is not in this batch.").format(res.get("claim")))
            claim = host.get_doc("Insurance Claim", row.insurance_claim)
            if res.get("vetted_amount") in (None, ""):
                if not strip_html(res.get("query_note") or "").strip():
                    host.throw(_("{0}: record the approved amount or the HMO's query.").format(claim.name))
                host.db.set_value("HMO Claim Batch Item", row.name, {"item_status": "Queried", "query_note": res["query_note"]}, update_modified=False)
                continue
            reason_link = res.get("denial_reason_link")
            text = res.get("reason") or (host.db.get_value("HMO Denial Reason", reason_link, "reason_name") if reason_link else None)
            claim.record_decision(flt(res["vetted_amount"]), denial_reason=text, notes=res.get("query_note"), denial_reason_link=reason_link)
            host.db.set_value("HMO Claim Batch Item", row.name, {"denial_reason_code": reason_link, "query_note": res.get("query_note")}, update_modified=False)
        self.refresh_from_claims()

    def refresh_from_claims(self):
        """Bring every line, the totals and the batch status up to date with its claims (called after any decision or payment)."""
        self.reload()
        rows = []
        for r in self.claims:
            c = host.db.get_value("Insurance Claim", r.insurance_claim, ["claim_status", "total_approved_amount", "total_billed_amount", "payment_amount", "writeoff_amount", "wht_amount"], as_dict=True)
            status = hc.item_status_from_claim(c.claim_status, c.total_approved_amount, c.total_billed_amount)
            if status == "Included" and (host.db.get_value("HMO Claim Batch Item", r.name, "query_note") or "").strip():
                status = "Queried"  # the HMO raised a query on this claim and has not yet decided it
            host.db.set_value("HMO Claim Batch Item", r.name, {"item_status": status, "vetted_amount": flt(c.total_approved_amount), "paid_amount": flt(c.payment_amount)}, update_modified=False)
            rows.append({"claim_amount": flt(c.total_billed_amount), "vetted_amount": flt(c.total_approved_amount), "paid_amount": flt(c.payment_amount), "written_off": flt(c.writeoff_amount), "wht": flt(c.wht_amount),
                "decided": status in ("Approved", "Partially Approved", "Denied", "Paid"), "status": status})
        values = hc.batch_totals(rows)
        new_status = hc.derive_batch_status([r["status"] for r in rows], bool(self.acknowledgement_ref), self.status not in EDITABLE)
        if new_status and self.status not in ("Closed", "Cancelled"):
            values["status"] = new_status
        for k, v in values.items():
            host.db.set_value("HMO Claim Batch", self.name, k, v, update_modified=False)
        return values

    @host.whitelist()
    def close_batch(self):
        self.check_permission("write")
        self._only("Paid", "Partially Paid", "Under Vetting")
        values = self.refresh_from_claims()
        if flt(values["total_outstanding"]) > 0.005:
            host.throw(_("{0} is still owed by the HMO. Record the remittance, or write the balance off, before closing.").format(values["total_outstanding"]))
        self.db_set("status", "Closed")

    @host.whitelist()
    def cancel_batch(self, reason):
        self.check_permission("write")
        self._only(*EDITABLE)
        if not strip_html(reason or "").strip():
            host.throw(_("Give the reason for cancelling the batch."))
        self.db_set("status", "Cancelled")


def refresh_batches_for_claims(claim_names):
    """After a payment or decision on claims, bring their batches up to date."""
    for name in {host.db.get_value("Insurance Claim", c, "claim_batch") for c in claim_names} - {None}:
        host.get_doc("HMO Claim Batch", name).refresh_from_claims()
