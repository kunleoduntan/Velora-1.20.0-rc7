"""Canonical healthcare invoice facts shared by the producer and ERP validator."""
from collections import Counter
from decimal import Decimal
from . import host
from .utils import billing, billing_math as bm
from .ledger import money


def patient_rows(source, side):
    rows = []
    tax = Decimal(0)
    for r in source.invoice_items:
        insurer_net = money(r.insurance_net_amount)
        insurer_tax = money(r.insurance_amount) - insurer_net
        net = insurer_net if side == 'insurer' else money(r.amount) - insurer_net
        expected_tax = insurer_tax if side == 'insurer' else money(r.tax_amount) - insurer_tax
        if not net and not expected_tax:
            continue
        if net <= 0 or expected_tax < 0:
            host.throw('Invalid healthcare invoice share.')
        rate = Decimal(str(r.tax_rate or 0))
        line = dict(item_code=r.item_code, uom=r.uom, item_name=r.item_name,
                    description=r.description, qty=r.qty, rate=r.rate, kind=r.kind, tax_rate=rate)
        parts = bm.share_lines([line], [{side: float(net)}], side)
        # No invented effective tax rates or rounding plugs. Reject unsupported tax splits.
        computed = sum((money(money(Decimal(str(x['qty']))*Decimal(str(x['rate'])))*rate/100) for x in parts), Decimal(0))
        if computed != expected_tax and billing.ledger.integrated():
            host.throw('Healthcare line tax allocation differs from ERP line rounding; review before posting.')
        rows.extend(parts)
        tax += expected_tax
    return rows, tax


def signature(line):
    return (str(line.get('item_code') or ''), str(line.get('uom') or ''), str(line.get('account') or ''),
        str(line.get('tax_account') or ''), str(line.get('cost_centre') or ''),
        Decimal(str(line.get('quantity') or 0)), Decimal(str(line.get('rate') or 0)),
        money(line.get('amount')), Decimal(str(line.get('tax_rate') or 0)), money(line.get('tax_amount')))


def validate_invoice(doc, source):
    if source.doctype == 'Patient Invoice':
        patient = host.db.get_value('Healthcare Patient', source.patient, 'customer')
        insurer = host.db.get_value('Healthcare Insurance Company', source.insurance_company, 'customer') if source.insurance_company else None
        if patient and patient == insurer:
            host.throw('Patient and insurer must have separate customer accounts.')
        if doc.party == patient and patient:
            side, total = 'patient', money(source.patient_responsibility)
        elif doc.party == insurer and insurer:
            side, total = 'insurer', money(source.insurance_coverage)
        else:
            host.throw('ERP invoice customer does not match the healthcare source.')
        rows, tax = patient_rows(source, side)
        default_account, accounts = billing.cfg('income_account'), billing.invoice_accounts()
        if doc.currency != source.currency or doc.invoice_date != source.invoice_date or doc.due_date != source.due_date:
            host.throw('ERP invoice dates and currency must match the healthcare source.')
    elif source.doctype == 'HMO Capitation Run':
        customer = host.db.get_value('Healthcare Insurance Company', source.hmo, 'customer')
        if not customer or doc.party != customer:
            host.throw('ERP invoice customer does not match the capitation source.')
        rows = [dict(qty=source.lives_count, rate=bm.money(source.rate_per_life), kind='Other')]
        total, tax = money(source.total_amount), Decimal(0)
        default_account, accounts = billing.cfg('capitation_income_account') or billing.cfg('income_account'), {}
    else:
        host.throw('Unsupported healthcare invoice source.')
    if doc.currency != billing.cfg('default_currency') or Decimal(str(doc.exchange_rate)) != 1 or doc.party_reference != source.name or doc.posting_date != doc.invoice_date:
        host.throw('ERP invoice must retain healthcare source reference, base currency and posting date.')
    expected = []
    for r in rows:
        net = money(Decimal(str(r['qty']))*Decimal(str(r['rate'])))
        rate = Decimal(str(r.get('tax_rate') or 0))
        expected.append(signature(dict(item_code=r.get('item_code'),uom=r.get('uom'),account=accounts.get(r.get('kind')) or default_account,
            tax_account=billing.cfg('tax_account') if rate else None,cost_centre=billing.cfg('cost_center'),quantity=r['qty'],rate=r['rate'],amount=net,tax_rate=rate,tax_amount=money(net*rate/100))))
    if Counter(expected) != Counter(signature(l) for l in doc.lines) or money(doc.grand_total) != total or money(doc.tax_amount) != tax:
        host.throw('ERP invoice lines, accounts or amounts differ from the submitted healthcare source.')
