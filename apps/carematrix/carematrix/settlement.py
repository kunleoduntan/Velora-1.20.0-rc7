"""Atomic HMO settlement controls shared by claim and capitation controllers."""
from functools import wraps
from velora import db
from . import host, ledger, standalone

def atomic_settlement(fn):
    @wraps(fn)
    def wrapped(self, *args, **kwargs):
        self.check_permission('write')
        with db.transaction():
            standalone.party_lock(self.name)
            self.reload()
            return fn(self, *args, **kwargs)
    return wrapped

def require_new_reference(source, reference):
    if not isinstance(reference,str) or not reference.strip() or reference != reference.strip():
        host.throw('Enter a nonblank payment reference without surrounding spaces.')
    filters={'source_doctype':source[0],'source_document':source[1],'docstatus':['!=',2]}
    if ledger.integrated():
        filters['instrument_reference']=reference
        exists=host.db.exists('Receipt',filters)
    else:
        filters.update(event_type='Receipt',external_reference=reference)
        exists=host.db.exists(standalone.EVENT,filters)
    if exists: host.throw('Payment reference already recorded for this source; reconcile the existing receipt.')

def deduction_account(field, label):
    if not ledger.integrated():
        return label # descriptive operational deduction category; not an invented GL account
    account=ledger.cfg(field)
    if not account: host.throw('Configure '+label+' account before settlement.')
    return account

def require_posted(name, posted):
    if not posted: host.throw('Receipt '+str(name)+' requires ERP approval; settlement has not been recorded. Use an approved native workflow and reconcile before retrying.')
