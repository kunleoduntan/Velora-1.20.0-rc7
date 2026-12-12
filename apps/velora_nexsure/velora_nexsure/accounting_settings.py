from velora import Document, db, get_doc, throw
from velora.db.tables import get_table
from velora.meta.registry import registry
from sqlalchemy import select
SETTINGS = 'Underwriting Accounting Settings'
ROLES = {'premium_advance_account': 'Liability', 'return_premium_payable_account': 'Liability', 'claims_expense_account': 'Expense', 'claims_liability_account': 'Liability', 'collection_bank_account': 'Bank', 'claims_bank_account': 'Bank'}
def validate_mapping(role, name):
    if not name: throw(f'Configure {role} in {SETTINGS}')
    if 'velora_erp' not in registry.apps: throw('Accounting configuration requires VeloraERP')
    kind = ROLES[role]
    if kind == 'Bank':
        b = get_doc('Bank Account', name)
        a = get_doc('Account', b.gl_account)
        if b.disabled or b.currency != 'NGN' or a.disabled or a.is_group or a.root_type != 'Asset' or a.account_type not in ('BANK','CASH') or not a.reconciliation_required:
            throw(f'Invalid bank mapping: {role}')
    else:
        a = get_doc('Account', name)
        if a.disabled or a.is_group or a.is_control_account or a.requires_party or a.root_type != kind:
            throw(f'Invalid {kind} account mapping: {role}')
    return name
STANDARD_ACCOUNTS = {'premium_advance_account': 'Premium advances received', 'return_premium_payable_account': 'Return premium payable',
                     'claims_expense_account': 'Claims expense', 'claims_liability_account': 'Claims liability'}


def map_standard_accounts(doc):
    """Fill the empty account fields from accounts of the NexSure chart pack, found by name. Never changes a field that is already set."""
    from velora import get_list
    if 'velora_erp' not in registry.apps:
        return 'VeloraERP is not installed, so there are no accounts to map.'
    rows = get_list('Account', fields=['name', 'account_name', 'disabled', 'is_group'], limit=200000, ignore_permissions=True)
    by_name = {' '.join(str(r['account_name']).lower().split()): r for r in rows if not r.get('disabled') and not r.get('is_group')}
    lines = []
    for field, wanted in STANDARD_ACCOUNTS.items():
        label = field.replace('_account', '').replace('_', ' ').capitalize()
        if doc.get(field):
            lines.append(f'{label}: already mapped, left alone')
            continue
        hit = by_name.get(' '.join(wanted.lower().split()))
        if hit:
            doc.set(field, hit['name']); lines.append(f'{label}: mapped to {hit["name"]} ({wanted})')
        else:
            lines.append(f'{label}: no account named "{wanted}" yet. Apply the NexSure chart pack (Migration Centre, Chart packs), then save again.')
    return '\n'.join(lines)


class UnderwritingAccountingSettings(Document):
    def validate(self):
        if self.get('apply_standard_accounts'):
            self.apply_standard_accounts = 0
            self.account_setup_note = map_standard_accounts(self)
        if self.configuration_name != 'Default' or self.name != 'Default': throw('Use company-local Default configuration')
        for role in ROLES:
            if self.get(role): validate_mapping(role,self.get(role))
        if self.premium_advance_account and self.premium_advance_account == self.return_premium_payable_account:
            throw('Advance and refund payable must be separate accounts')
def resolve_accounts(doc, mapping):
    t = get_table(SETTINGS)
    row = db.conn().execute(select(t).where(t.c.name=='Default').with_for_update()).mappings().first()
    if row is None: throw(f'Configure {SETTINGS} (Default) before processing')
    old = None if doc.is_new() else get_doc(doc.doctype,doc.name)
    for field, role in mapping.items():
        value = validate_mapping(role,row[role])
        if old is not None and old.get(field) != value: throw(f'Accounting mapping changed for {field}; review the approved mapping before proceeding')
        if doc.get(field) and doc.get(field) != value: throw(f'{field} differs from configured account mapping')
        doc.set(field,value)


def resolve_bank(doc, role, fallback=None):
    """Optional default, never an override of an explicitly selected bank."""
    selected = doc.get('bank_account')
    if not selected:
        t = get_table(SETTINGS)
        row = db.conn().execute(select(t).where(t.c.name=='Default')).mappings().first()
        selected = (row[role] if row is not None else None) or fallback
    if not selected:
        throw('Select an authorised settlement Bank Account')
    doc.set('bank_account', validate_mapping(role, selected))


def readiness(filters):
    from velora.exceptions import DoesNotExistError, ValidationError, PermissionDenied
    from velora.reporting.model import Column, ReportBuilder
    rb = ReportBuilder('Accounting Mapping Readiness', [Column('role','Accounting Role'),Column('account','Configured Account'),Column('expected','Expected Type'),Column('status','Status')])
    try:
        config = get_doc(SETTINGS,'Default')
    except DoesNotExistError:
        config = None
    for role, kind in ROLES.items():
        name = config.get(role) if config else None
        status = 'Valid mapping'
        if not name: status = 'Optional default not set' if kind == 'Bank' else 'Missing configuration'
        else:
            try: validate_mapping(role,name)
            except (DoesNotExistError, ValidationError): status = 'Invalid mapping'
            except PermissionDenied: status = 'Account access required'
        rb.row(dict(role=role.replace('_',' ').title(),account=name,expected=kind,status=status))
    return rb.build(notes=['Checks current configured accounts only. Does not certify transaction eligibility, accounting measurement, reconciliation or production readiness.'])
