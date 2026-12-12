from datetime import timedelta
from decimal import Decimal as D
import pytest
import velora
from velora import get_doc
from velora.exceptions import ValidationError
from test_investments_v282 import setup_inv, fd, make_tx, post, bal, JAN1
from velora_erp.investments import jobs, effective_interest


def test_effective_interest_posts_and_reverses(tmp_path):
    a,_=setup_inv(tmp_path)
    try:
        inv=fd(a, acquisition_costs=2000, use_effective_interest=1)
        mid=JAN1+timedelta(days=75)
        _, expected=effective_interest.maturity_only(inv, mid)
        acc=post(make_tx(inv,'Income Accrual',mid))
        assert acc.amount==expected
        assert bal(a,'1510')==expected and bal(a,'4100')==-expected
        with pytest.raises(ValidationError):
            make_tx(inv,'Full Disposal',mid+timedelta(days=1),amount=1000000)
        mat=post(make_tx(inv,'Maturity',inv.maturity_date))
        inv.reload()
        assert mat.amount==inv.principal+inv.expected_gross_income
        assert mat.wht_amount==D('5950.69')
        assert inv.income_accrued==inv.expected_gross_income-2000
        assert inv.income_received==inv.income_accrued
        assert inv.schedule[0].status=='Received'
        assert bal(a,'1500')==bal(a,'1510')==0 and mat.gain_loss==0
        assert bal(a,'4100')==-inv.income_accrued
        mat.cancel(ignore_permissions=True,reason='Test reversal')
        inv.reload()
        assert inv.status=='Active' and bal(a,'1510')==expected
        assert bal(a,'1500')==1002000
        acc.reload(); acc.cancel(ignore_permissions=True,reason='Test reversal')
        assert bal(a,'4100')==bal(a,'1510')==0
    finally: velora.shutdown()


def test_policy_rejects_unsupported_terms_and_backdated_posting(tmp_path):
    a,_=setup_inv(tmp_path)
    try:
        with pytest.raises(ValidationError,match='payable at maturity'):
            fd(a,use_effective_interest=1,payment_mode='Upfront')
        with pytest.raises(ValidationError,match='Negative effective yield'):
            fd(a,use_effective_interest=1,acquisition_costs=100000)
        inv=fd(a,use_effective_interest=1)
        earlier=make_tx(inv,'Income Accrual',JAN1+timedelta(days=20))
        post(make_tx(inv,'Income Accrual',JAN1+timedelta(days=40)))
        with pytest.raises(ValidationError,match='later investment transaction'):
            earlier.submit(ignore_permissions=True)
    finally: velora.shutdown()


def test_job_honours_configured_workflow(tmp_path):
    from wf_helpers import install_approval, decide
    from test_cash_transactions import APPROVER
    a,_=setup_inv(tmp_path)
    try:
        inv=fd(a,use_effective_interest=1)
        install_approval('Investment Transaction')
        as_of=JAN1+timedelta(days=30)
        first=jobs.accrue_all(as_of)
        assert not first['failed'] and not first['posted'] and len(first['drafts'])==1
        name=first['drafts'][0]
        assert jobs.accrue_all(as_of)['drafts']==[name]
        assert bal(a,'1510')==0
        decide('Investment Transaction',name,'Approve',APPROVER)
        get_doc('Investment Transaction',name).submit(ignore_permissions=True)
        assert bal(a,'1510')>0
        assert jobs.accrue_all(as_of)['posted']==[]
    finally: velora.shutdown()
