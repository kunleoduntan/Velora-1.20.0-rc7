"""Policy preparation and restricted full-prepayment issuance."""
from decimal import Decimal
from datetime import timedelta
from velora import Document, throw
from .underwriting import linked, day, key, money
from .controls import amount

def check_renewal(doc):
    """A renewal is a fresh, separately quoted and paid contract, never an overwrite."""
    if not doc.renewal_request:
        if doc.renewed_from:
            throw('Renewed-from policy must be derived from renewal request')
        return None
    from velora import get_doc, db
    from velora.db.tables import get_table
    from sqlalchemy import select
    from .premium_collection import lock
    request = linked('Policy Amendment', doc.renewal_request)
    if request.change_type != 'Renewal':
        throw('Select a renewal request, not another policy amendment')
    lock('Policy Contract', request.insurance_contract)
    previous = linked('Policy Contract', request.insurance_contract)
    from .return_premium import active_return
    if active_return(previous.name):
        throw('Policy under return premium review or terminated cannot renew through this route')
    if previous.docstatus != 1 or not previous.bound_on or not previous.bound_receipt:
        throw('Renewal requires a previously issued policy')
    if previous.name == doc.name:
        throw('A policy cannot renew itself')
    if doc.renewed_from and doc.renewed_from != previous.name:
        throw('Renewal predecessor differs from request')
    if day(doc.proposed_inception) != day(previous.proposed_expiry) + timedelta(days=1) or day(request.requested_effective_date) != day(doc.proposed_inception):
        throw('Renewal must commence on the day following the previous expiry')
    if key(previous.policyholder_name) != key(doc.policyholder_name) or previous.currency != doc.currency:
        throw('Renewal policyholder or currency differs from previous policy')
    if not key(doc.renewal_identity_evidence):
        throw('Documented policyholder and insured risk identity verification required for renewal')
    old_q = get_doc('Underwriting Quotation', previous.quotation)
    new_q = get_doc('Underwriting Quotation', doc.quotation)
    old_v = get_doc('Underwriting Product Version', old_q.product_version)
    new_v = get_doc('Underwriting Product Version', new_q.product_version)
    if old_q.name == new_q.name or (old_v.insurance_product, old_v.insurance_class, old_v.insurance_profile) != (new_v.insurance_product, new_v.insurance_class, new_v.insurance_profile):
        throw('Renewal requires a new quotation for the same product, class and insurer')
    t = get_table('Policy Contract')
    if db.conn().execute(select(t.c.name).where(t.c.renewed_from == previous.name, t.c.docstatus != 2, t.c.name != (doc.name or '')).limit(1)).first():
        throw('An active successor already exists for this policy')
    doc.renewed_from = previous.name
    return previous


class PolicyPreparation(Document):
    def validate(self):
        kind=self.doctype
        if kind=='Underwriting Review':
            case=linked('Underwriting Case',self.underwriting_case)
            if not self.is_new() and self._old and any(self._old.get(k)!=self.get(k) for k in ('underwriting_case','review_notes')):
                throw('Review evidence is preserved; create a new review for revisions')
            self.referral_required=case.authority_exceeded
            return
        if not self.is_new():
            if kind=='Policy Contract':
                from velora import get_doc
                old=get_doc(kind,self.name)
                if any(self.get(f.fieldname)!=old.get(f.fieldname) for f in self.meta.value_fields if f.fieldname!='workflow_state'):throw('Cannot alter the approved policy proposal during issuance')
                for f in self.meta.table_fields:
                    if [[r.get(x.fieldname) for x in r.meta.value_fields] for r in self.get(f.fieldname) or []]!=[[r.get(x.fieldname) for x in r.meta.value_fields] for r in old.get(f.fieldname) or []]:throw('Cannot alter approved policy coverage during issuance')
                check_renewal(self)
                return
            throw('Preserved proposal; create a new record for revisions')
        if kind=='Policy Contract':
            case=linked('Underwriting Case',self.underwriting_case)
            q=linked('Quotation',case.quotation)
            v=linked('Product Version',q.product_version)
            if v.docstatus==2:throw('Withdrawn product version cannot be used for a new contract proposal')
            if not day(q.quotation_date)<=day(self.proposed_inception)<=day(q.valid_till):
                throw('Proposed inception must be within quotation validity')
            if day(self.proposed_expiry)<day(self.proposed_inception):
                throw('Expiry must not precede inception')
            self.quotation=q.name; self.policyholder_name=q.prospect_name
            self.currency=q.currency; self.quoted_premium=q.gross_premium
            self.calculation_basis=q.calculation_basis
            terms={key(r.coverage_name):r for r in v.coverages}
            self.set('contract_coverages',[])
            for r in q.covers:
                t=terms[key(r.coverage_name)]
                self.append('contract_coverages',dict(coverage_name=r.coverage_name,sum_insured=r.sum_insured,deductible=t.deductible,exclusions=t.exclusions,base_premium=r.base_premium))
            # Review readiness is evidence from the native workflow instance, not a user-supplied status.
            self.review_readiness='No completed review linked'
            if self.underwriting_review:
                from velora import workflows
                review=linked('Underwriting Review',self.underwriting_review)
                if review.underwriting_case!=case.name:
                    throw('Review must belong to the same underwriting case')
                wf=workflows.document_workflow(review.doctype,review.name)
                if not wf or wf.get('status')!='Completed' or not wf.get('locked') or not wf.get('submit_ready') or not wf.get('history') or wf.get('state_field')!='workflow_state':
                    throw('Review requires a completed, locked, submission-authorised native workflow')
                if review.workflow_state!=wf.get('state'):
                    throw('Review state does not reconcile to workflow evidence')
                self.review_readiness='Review evidence recorded - not authority to bind'
            self.coverage_status='Proposal only - not insured'
            self.bound_on=None;self.bound_receipt=None
            check_renewal(self)
            return
        c=linked('Policy Contract',self.insurance_contract)
        from .return_premium import active_return
        from .premium_collection import lock
        lock('Policy Contract', c.name)
        if active_return(c.name):
            throw('Policy under return premium review or terminated cannot accept new policy amendments or allocation proposals')
        if kind=='Policy Amendment':
            when=day(self.requested_effective_date)
            if self.change_type=='Renewal':
                if when<=day(c.proposed_expiry):throw('Renewal must follow proposed expiry')
            elif not day(c.proposed_inception)<=when<=day(c.proposed_expiry):
                throw('Requested date outside proposed term')
            if not key(self.reason):throw('Reason required')
            self.processing_status='Request only - no effect on coverage or balances'
        elif kind=='Coinsurance Arrangement':
            own=amount(self.own_share_percent,'own share',100)
            if own<=0:throw('Positive own share required')
            total=own;seen=set();premium=amount(c.quoted_premium,'quoted premium'); allocated=money(premium*own/100)
            self.own_allocated_premium=float(allocated);self.currency=c.currency
            for r in self.participating_insurers or []:
                k=key(r.insurer_name)
                if not k or k in seen:throw('Insurers must be nonblank and unique')
                seen.add(k); share=amount(r.share_percent,'share',100)
                if share<=0:throw('Positive share required')
                total+=share; part=money(premium*share/100);r.allocated_premium=float(part);allocated+=part
            if not seen or total!=100:throw('Coinsurance shares must total 100 percent')
            if allocated!=premium:throw('Rounded allocations do not reconcile; revise shares')
        elif kind=='Premium Schedule':
            total=Decimal(0);previous=None
            for r in self.instalments or []:
                due=day(r.due_date)
                if not day(c.proposed_inception)<=due<=day(c.proposed_expiry) or (previous and due<=previous):throw('Instalment dates must be within proposed term and strictly ascending')
                previous=due; value=amount(r.instalment_amount,'instalment')
                if value<=0 or money(value)!=value:throw('Positive two-decimal instalments required')
                total+=value
            if not previous or total!=amount(c.quoted_premium,'quoted premium'):throw('Instalments must reconcile to quoted premium')
            self.currency=c.currency; self.scheduled_premium=float(total);self.billing_status='Proposal only - not billed'
        else:throw('Unsupported insurance transaction')
    def before_submit(self):
        if self.doctype!='Policy Contract':throw('Submission not supported')
        from datetime import date
        from sqlalchemy import select
        from velora import db,get_doc
        from velora.db.tables import get_table
        from .premium_collection import SOURCE,erp_ready,lock,require_workflow,check_proposal,receipts,validate_advance_receipt
        erp_ready();old=get_doc(self.doctype,self.name);q=check_proposal(old)
        lock('Underwriting Quotation',q.name);lock('Underwriting Product Version',q.product_version);q=check_proposal(old)
        require_workflow(self)
        previous = check_renewal(self)
        if previous:
            from .transaction_closure import active_posting
            active_posting('Receipt', previous.bound_receipt)
        if not key(self.binding_evidence):throw('Documented binding and tax/levy review evidence required')
        today=date.today()
        if not day(q.quotation_date)<=today<=day(q.valid_till) or not today<=day(self.proposed_inception)<=day(self.proposed_expiry):throw('Issuance must be within quotation validity and cannot backdate inception')
        t=get_table(self.doctype)
        if db.conn().execute(select(t.c.name).where(t.c.quotation==q.name,t.c.docstatus==1,t.c.name!=self.name).limit(1)).first():throw('Quotation already bound')
        a=get_table(SOURCE);rows=db.conn().execute(select(a.c.name).where(a.c.policy_contract==self.name,a.c.docstatus==1)).scalars().all()
        if len(rows)!=1:throw('Exactly one submitted premium advance collection required')
        source=get_doc(SOURCE,rows[0]);rs=receipts(source.name)
        if len(rs)!=1 or rs[0].docstatus!=1 or not rs[0].posting_batch:throw('A posted ERP premium advance receipt is required')
        r=get_doc('Receipt',rs[0].name);validate_advance_receipt(r,source,'submit')
        if day(source.receipt_date)>today:throw('Premium receipt cannot be future dated at issuance')
        self.bound_on=today;self.bound_receipt=r.name;self.coverage_status='Issued - subject to contractual dates and terms';self.review_readiness='Approved for restricted issuance'
    def on_submit(self):
        if self.doctype == 'Policy Contract' and self.renewal_request:
            from velora import db
            from velora.db.tables import get_table
            from sqlalchemy import update
            t = get_table('Policy Amendment')
            db.conn().execute(update(t).where(t.c.name == self.renewal_request).values(processing_status=f'Renewal issued - {self.name}'))
    def on_cancel(self):
        if self.doctype == 'Policy Contract' and self.renewal_request:
            from velora import db
            from velora.db.tables import get_table
            from sqlalchemy import update
            t = get_table('Policy Amendment')
            db.conn().execute(update(t).where(t.c.name == self.renewal_request).values(processing_status=f'Renewal cancelled - {self.name}'))
    def before_cancel(self):
        if self.doctype != 'Policy Contract':throw('Cancellation not supported')
        from .transaction_closure import verify_policy_cancellation
        verify_policy_cancellation(self)
    def before_delete(self):throw('Deletion disabled for preserved preparation records')
