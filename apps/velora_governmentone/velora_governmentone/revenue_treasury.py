"""Government revenue and treasury controls over real native ERP sources.

Authorisation documents contain attribution and evidence, not editable GL rows.
Native Receipt/Payment controllers post and cancel the accounting. Verified
active ledger records are the source of actual revenue and cash movements.
"""
from collections import defaultdict
import json
from decimal import Decimal
from sqlalchemy import select, func
from velora import Document, get_doc, throw
from velora.db import conn
from velora.db.tables import get_table
from .budget import amount
from .erp_integration import active, names, dec, base_only, verify_posting
from .ledger import lock_year

REVENUE_TYPES=('Revenue Receipt','Revenue Remittance')
TRANSFER='Internal Bank Transfer'


def scope(mda, fund=None, programme=None):
    if mda:
        m=get_doc('MDA',mda,ignore_permissions=True)
        if m.is_group or not m.active: throw('Active leaf MDA required.')
    if fund:
        f=get_doc('Fund',fund,ignore_permissions=True)
        if f.is_group or not f.active or (f.mda and mda and f.mda!=mda): throw('Fund not available to MDA.')
    if programme:
        p=get_doc('Programme',programme,ignore_permissions=True)
        if p.is_group or not p.active: throw('Active leaf programme required.')


def year_date(year,date):
    fy=get_doc('Financial Year',year,ignore_permissions=True)
    if not date or not str(fy.start_date)<=str(date)<=str(fy.end_date): throw('Transaction date outside financial year.')


def lock_native(dt,name):
    t=get_table(dt)
    status=conn().execute(select(t.c.name).where(t.c.name==name).with_for_update()).first()
    if not status: throw(f'Native {dt} is missing.')


def treasury(name,*,mda=None,fund=None,bank_only=False,check_active=True):
    t=get_doc('Treasury Account',name,ignore_permissions=True)
    a=get_doc('Account',t.account,ignore_permissions=True)
    if check_active and (not t.active or a.disabled or a.is_group): throw('Active treasury account required.')
    if a.root_type!='Asset' or a.account_type not in ({'BANK'} if bank_only else {'BANK','CASH'}): throw('Native treasury account must be an eligible bank or cash account.')
    if mda is not None and ((t.mda and t.mda!=mda) or (t.fund and t.fund!=fund)):
        throw('Treasury account is restricted to another MDA or fund.')
    return t


class TreasuryAccount(Document):
    def validate(self):
        a=get_doc('Account',self.account)
        if a.root_type!='Asset' or a.account_type not in {'BANK','CASH'} or a.disabled or a.is_group: throw('Select an enabled leaf native bank or cash account.')
        scope(self.mda,self.fund)
        if self.fund:
            f=get_doc('Fund',self.fund)
            if f.mda and self.mda!=f.mda: throw('Fund-restricted treasury account must specify its owning MDA.')
        if self._old and any(getattr(self,k)!=self._old.get(k) for k in ('account','mda','fund')):
            for dt,field in [('Revenue Receipt','treasury_account'),('Revenue Remittance','treasury_account'),('Treasury Transfer','from_account'),('Treasury Transfer','to_account')]:
                if names(dt,docstatus=1,**{field:self.name}): throw('Treasury scope is fixed while submitted authorisations reference it.')


def bindings(receipt,include_drafts=False):
    found=[]
    for dt in REVENUE_TYPES:
        t=get_table(dt)
        q=select(t.c.name).where(t.c.receipt_reference==receipt,t.c.docstatus.in_([0,1] if include_drafts else [1]))
        found += [get_doc(dt,n,ignore_permissions=True) for n in conn().execute(q).scalars()]
    if len(found)>1: throw('Only one live government revenue authorisation may reference a native receipt.')
    return found[0] if found else None


def revenue_values(binding,receipt,*,check_active=True):
    """Return actual gross by income head, deductions by expense head and net."""
    base_only(receipt)
    year_date(binding.fiscal_year,receipt.posting_date)
    if check_active: scope(binding.mda,binding.fund,binding.programme)
    t=treasury(binding.treasury_account,mda=binding.mda,fund=binding.fund,check_active=check_active)
    if receipt.cash_account!=t.account or receipt.purpose!='Other Income' or receipt.transaction_type==TRANSFER:
        throw('Use a native Other Income Receipt into the selected treasury account.')
    if receipt.is_shared_cost or receipt.is_amortised_cost or receipt.party_type or receipt.customer or receipt.supplier or receipt.employee:
        throw('Party settlement and cost treatment are not supported on government direct revenue receipts.')
    ref=(receipt.external_reference or '').strip()
    if not ref: throw('Native receipt requires a genuine bank or collection reference.')
    income=defaultdict(Decimal); deductions=defaultdict(Decimal)
    for line in receipt.lines:
        if any(getattr(line,k,None) for k in ('party','party_type','invoice_reference','allocation_amount','tax_code','tax_rate','tax_amount','taxable_amount','tax_jurisdiction')):
            throw('Government direct revenue lines must not contain settlement or tax allocation fields.')
        a=get_doc('Account',line.account,ignore_permissions=True)
        if a.is_group or (check_active and a.disabled) or a.is_control_account: throw('Revenue and deduction lines require enabled non-control leaf accounts.')
        side=(line.entry_side or 'Credit').title()
        if a.root_type=='Income' and side=='Credit': income[a.name]+=amount(line.amount)
        elif binding.doctype=='Revenue Remittance' and a.root_type=='Expense' and side=='Debit': deductions[a.name]+=amount(line.amount)
        else: throw('Use income credit lines and, for remittances only, explicit deduction expense debit lines.')
    gross=sum(income.values(),Decimal(0)); deduct=sum(deductions.values(),Decimal(0)); net=gross-deduct
    if gross<=0 or net<=0 or net!=amount(receipt.total_amount): throw('Gross revenue less actual deductions must equal the positive native bank receipt.')
    if check_active:
        m=get_doc('MDA',binding.mda,ignore_permissions=True); g=get_doc('Government',m.government,ignore_permissions=True)
        cap=dec(g.max_remittance_deduction_percent)
        if cap and deduct*100>gross*cap: throw('Agent deductions exceed the configured government deduction cap.')
    return income,deductions,gross,deduct,net,ref


def revenue_snapshot(income,deductions):
    return json.dumps({"income":{k:str(v.quantize(Decimal(".01"))) for k,v in sorted(income.items())},"deductions":{k:str(v.quantize(Decimal(".01"))) for k,v in sorted(deductions.items())}},sort_keys=True)


def verify_revenue(binding,receipt,*,check_active=True,posted=False):
    income,deductions,gross,deduct,net,ref=revenue_values(binding,receipt,check_active=check_active)
    if (dec(binding.gross_amount),dec(binding.deductions_total),dec(binding.net_amount),binding.bank_reference,str(binding.posting_date))!=(gross,deduct,net,ref,str(receipt.posting_date)):
        throw('Native receipt changed after government authorisation. Cancel the authorisation and prepare a new one.')
    if binding.account_snapshot!=revenue_snapshot(income,deductions):
        throw('Native receipt account allocations differ from authorised revenue snapshot.')
    if posted:
        expected={a:[Decimal(0),v] for a,v in income.items()}
        expected.update({a:[v,Decimal(0)] for a,v in deductions.items()})
        expected[receipt.cash_account]=[net,Decimal(0)]
        verify_posting(receipt,expected,binding.fiscal_year)
    return income,deductions


class RevenueBinding(Document):
    def validate(self):
        self.receipt_reference=(self.receipt_reference or '').strip()
        receipt=get_doc('Receipt',self.receipt_reference)
        if receipt.docstatus!=0: throw('Reference a native draft Receipt before authorising revenue.')
        income,deductions,gross,deduct,net,ref=revenue_values(self,receipt)
        self.account_snapshot=revenue_snapshot(income,deductions)
        self.gross_amount=gross; self.deductions_total=deduct; self.net_amount=net; self.bank_reference=ref; self.posting_date=receipt.posting_date
        if not self.approval_reference or not self.approval_reference.strip() or not self.reason or not self.reason.strip(): throw('Revenue evidence and description required.')

    def before_submit(self):
        lock_native('Receipt',self.receipt_reference)
        lock_year(self.fiscal_year)
        lock_native('Treasury Account',self.treasury_account)
        receipt=get_doc('Receipt',self.receipt_reference,ignore_permissions=True)
        if receipt.docstatus!=0: throw('Native Receipt must still be draft.')
        other=bindings(receipt.name)
        if other and (other.doctype,other.name)!=(self.doctype,self.name): throw('Receipt already has a submitted revenue authorisation.')
        # The same genuine bank reference cannot be allocated twice to the same account.
        for dt in REVENUE_TYPES:
            t=get_table(dt)
            matches=conn().execute(select(t.c.name).where(t.c.docstatus==1,t.c.treasury_account==self.treasury_account,func.upper(func.trim(t.c.bank_reference))==self.bank_reference.strip().upper())).scalars().all()
            if matches: throw('Duplicate collection reference for this treasury account.')
        verify_revenue(self,receipt)

    def before_cancel(self):
        lock_year(self.fiscal_year)
        if get_doc('Receipt',self.receipt_reference,ignore_permissions=True).docstatus==1:
            throw('Cancel the native Receipt before cancelling its revenue authorisation.')


def transfer_for(doc):
    if doc.transaction_type!=TRANSFER or not doc.transfer_reference: return None
    t=get_table('Treasury Transfer')
    matches=conn().execute(select(t.c.name).where(t.c.docstatus.in_([0,1]),t.c.transfer_reference==doc.transfer_reference.strip().upper())).scalars().all()
    if len(matches)>1: throw('Duplicate government treasury transfer reference.')
    return get_doc('Treasury Transfer',matches[0],ignore_permissions=True) if matches else None


def transfer_legs(auth):
    return {dt:active(dt,transaction_type=TRANSFER,transfer_reference=auth.transfer_reference) for dt in ('Payment','Receipt')}


def verify_leg(auth,doc,*,posted=False):
    base_only(doc)
    year_date(auth.fiscal_year,doc.posting_date)
    if str(doc.posting_date)<str(auth.posting_date): throw('Treasury transfer cannot precede its authorisation date.')
    src=treasury(auth.from_account,bank_only=True,check_active=not posted); dst=treasury(auth.to_account,bank_only=True,check_active=not posted)
    if doc.cash_account!=(src.account if doc.doctype=='Payment' else dst.account) or amount(doc.total_amount)!=amount(auth.amount):
        throw('Native transfer leg must match its authorised bank and amount.')
    if len(doc.lines)!=1: throw('Treasury transfer requires one native clearing line.')
    line=doc.lines[0]; clearing=get_doc('Account',line.account,ignore_permissions=True)
    if clearing.account_type!='INTERBANK_CLEARING' or amount(line.amount)!=amount(auth.amount): throw('Native interbank clearing account and authorised amount required.')
    v=amount(auth.amount)
    if posted:
        expected={src.account:[Decimal(0),v],clearing.name:[v,Decimal(0)]} if doc.doctype=='Payment' else {dst.account:[v,Decimal(0)],clearing.name:[Decimal(0),v]}
        verify_posting(doc,expected,auth.fiscal_year)
    return src,dst,clearing.name


class TreasuryTransfer(Document):
    def validate(self):
        self.transfer_reference=(self.transfer_reference or '').strip().upper()
        if not self.transfer_reference or not self.approval_reference or not self.approval_reference.strip() or not self.reason or not self.reason.strip(): throw('Transfer reference, approval evidence and reason required.')
        year_date(self.fiscal_year,self.posting_date); amount(self.amount)
        src=treasury(self.from_account,bank_only=True); dst=treasury(self.to_account,bank_only=True)
        if src.account==dst.account: throw('Treasury transfer requires different native bank accounts.')
        if src.fund and dst.fund and src.fund!=dst.fund and self.purpose!='Inter-Fund Transfer': throw('Different restricted funds require Inter-Fund Transfer purpose.')

    def before_submit(self):
        # Same lock as native transfer validation, then financial year.
        lock_native('Transaction Type',TRANSFER); lock_year(self.fiscal_year)
        if any(transfer_legs(self).values()): throw('Authorise government transfer before posting either bank leg.')

    def before_cancel(self):
        lock_native('Transaction Type',TRANSFER); lock_year(self.fiscal_year)
        legs=transfer_legs(self)
        if any(len(v)>1 for v in legs.values()): throw('Duplicate active native transfer legs; investigate.')
        # Cancel both actual source documents in the same native transaction.
        # No permission bypass: native cancellation checks and audit remain authoritative.
        for dt in ('Receipt','Payment'):
            if legs[dt]:
                doc=get_doc(dt,legs[dt][0].name)
                doc.flags.government_transfer_cancel=True
                doc.cancel(reason='Government treasury transfer cancellation: '+self.name)


def before_transfer_leg(doc,auth):
    lock_year(auth.fiscal_year)
    auth=transfer_for(doc)
    if not auth or auth.docstatus!=1: throw('Submit GovernmentOne Treasury Transfer authorisation first.')
    src,dst,_=verify_leg(auth,doc)
    if doc.doctype=='Payment':
        lock_native('Treasury Account',src.name)
        from velora_erp.finance.engine import get_account_balance
        if not src.allow_overdrawn and get_account_balance(src.account,as_of=doc.posting_date)<amount(doc.total_amount): throw('Insufficient source treasury bank balance.')
    else:
        legs=transfer_legs(auth)
        if len(legs['Payment'])!=1: throw('Submit the outgoing native Payment before the incoming transfer Receipt.')
        payment=legs['Payment'][0]
        if str(doc.posting_date)<str(payment.posting_date): throw('Incoming receipt cannot precede outgoing treasury payment.')
        _,_,clearing=verify_leg(auth,payment,posted=True)
        if doc.lines[0].account!=clearing: throw('Both native transfer legs must use the same clearing account.')


def before_cash_submit(doc):
    auth=transfer_for(doc)
    if auth: before_transfer_leg(doc,auth)
    if doc.doctype!='Receipt': return
    b=bindings(doc.name,include_drafts=True)
    if not b: return
    lock_year(b.fiscal_year); lock_native('Treasury Account',b.treasury_account)
    b=bindings(doc.name,include_drafts=True)
    if not b or b.docstatus!=1: throw('Submit government revenue authorisation before the native Receipt.')
    verify_revenue(b,doc)


def after_cash_submit(doc):
    auth=transfer_for(doc)
    if auth: verify_leg(auth,get_doc(doc.doctype,doc.name,ignore_permissions=True),posted=True)
    if doc.doctype=='Receipt':
        b=bindings(doc.name)
        if b:
            verify_revenue(b,get_doc('Receipt',doc.name,ignore_permissions=True),check_active=False,posted=True)
            from .ledger import position_map
            position_map(b.fiscal_year)


def before_cash_cancel(doc):
    auth=transfer_for(doc)
    if auth:
        lock_native('Transaction Type',TRANSFER); lock_year(auth.fiscal_year)
        legs=transfer_legs(auth)
        if all(legs.values()) and not getattr(doc.flags,'government_transfer_cancel',False):
            throw('Cancel the GovernmentOne Treasury Transfer to cancel both matched bank legs atomically.')
    if doc.doctype=='Receipt':
        b=bindings(doc.name)
        if b:
            lock_year(b.fiscal_year); lock_native('Treasury Account',b.treasury_account)
            t=treasury(b.treasury_account,check_active=False)
            from velora_erp.finance.engine import get_account_balance
            if not t.allow_overdrawn and get_account_balance(t.account)<amount(b.net_amount): throw('Revenue has already been swept or spent; restore the treasury balance before cancelling.')


def before_receipt_delete(doc):
    if bindings(doc.name,include_drafts=True): throw('Resolve the linked government revenue authorisation before deleting this receipt.')


def revenue_activity(year):
    """Verified collections by source, excluding authorisations with no posted receipt."""
    for dt in REVENUE_TYPES:
        for b in active(dt,fiscal_year=year):
            receipt=get_doc('Receipt',b.receipt_reference,ignore_permissions=True)
            if receipt.docstatus!=1: continue
            income,deductions=verify_revenue(b,receipt,check_active=False,posted=True)
            yield b,receipt,income,deductions
