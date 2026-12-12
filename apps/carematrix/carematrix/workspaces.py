"""Install native, editable operational workspaces; preserve user customisations."""
import re
from velora.application_workspaces import listing, save
from . import host
from .hub_config import SECTIONS

REPORTS={'front-desk':'CareMatrix Appointment Activity','emergency':'CareMatrix Emergency Activity','inpatient':'CareMatrix Admission Activity','theatre':'CareMatrix Theatre Activity','laboratory':'CareMatrix Laboratory Activity','pharmacy':'CareMatrix Pharmacy Activity','billing':'CareMatrix Invoice Activity','insurance':'CareMatrix Remittance Activity'}
PRIMARY={'front-desk':'Patient Appointment','clinical':'Patient Encounter','emergency':'Emergency Visit','inpatient':'Patient Admission','theatre':'Surgery','laboratory':'Lab Test Result','radiology':'Radiology Report','pharmacy':'Pharmacy Dispensing','billing':'Patient Invoice','insurance':'Insurance Claim','facilities':'CareMatrix Stock Batch','quality':'Incident Report','staff':'Healthcare Practitioner','admin':'CareMatrix Settings','specialty':'Care Plan'}

# The reception desk works in this order: find or register the patient, book or admit, take payment, check cover, then paperwork. Documents the desk needs that live in
# other sections (payments, insurance, emergency) are added to ITS workspace only; each document keeps exactly one home in hub_config.SECTIONS.
DESK_ORDER = ["Healthcare Patient", "Patient Appointment", "Emergency Visit", "Patient Admission", "Patient Payment", "Patient Invoice", "Health Insurance Policy",
              "HMO Authorization", "Patient Referral", "Patient Consent", "Patient Communication"]
DESK_LABELS = {"Healthcare Patient": "Patients", "Patient Appointment": "Appointments", "Emergency Visit": "Emergency Visits", "Patient Admission": "Admissions",
               "Patient Payment": "Take Payment", "Patient Invoice": "Invoices", "Health Insurance Policy": "Insurance Policies", "HMO Authorization": "HMO Authorisations",
               "Patient Referral": "Referrals", "Patient Consent": "Patient Consent", "Patient Communication": "Patient Communication"}


def section_shortcuts(s):
    """The shortcuts a section's workspace offers, in display order."""
    items = list(s["shortcuts"])
    if s["key"] != "front-desk":
        return items
    own = {x["doctype"]: x for x in items}
    head = [{**own.get(d, {"doctype": d, "group": "Front desk", "new": True}), "label": DESK_LABELS.get(d, own.get(d, {}).get("label", d))} for d in DESK_ORDER]
    return head + [x for x in items if x["doctype"] not in DESK_ORDER]


def ensure_workspaces():
    from .inventory_navigation import mode, allowed_document, reports, ERP_DOCS
    backend=mode()
    existing={r['name'] for r in listing() if r['scope']=='company'}
    created=[]
    for s in SECTIONS:
        name='CareMatrix — '+s['title']
        if name in existing: continue
        dt=PRIMARY.get(s['key'])
        if s['key']=='facilities' and backend=='ERP': dt='Warehouse'
        if not dt or not host.registry.exists(dt): continue
        meta=host.registry.get(dt)
        # Data widgets enforce native permissions at execution; workspace visibility follows the primary document's configured role list.
        roles=sorted({p.role for p in meta.permissions if p.read}|{'System Manager'})
        widgets=[dict(type='number',title='Current '+dt+' records',doctype=dt,filters=[['docstatus','!=',2]],width=1)]
        status=next((f.fieldname for f in meta.fields if f.fieldtype=='Select' and (f.fieldname.endswith('_status') or f.fieldname=='status')),None)
        if status: widgets.append(dict(type='group_by',title='By '+status.replace('_',' '),doctype=dt,field=status,filters=[['docstatus','!=',2]],width=2))
        for x in section_shortcuts(s):
            if allowed_document(x['doctype'],backend) and re.fullmatch(r'[A-Za-z0-9 _.-]+',x['doctype']):
                widgets.append(dict(type='shortcut',title=x['label'],route='#/app/'+x['doctype'],description=x['group'],width=1))
            if len(widgets)>=25: break
        if s['key'] in REPORTS:
            title=REPORTS[s['key']];widgets.append(dict(type='shortcut',title=title,route='#/report/'+title,width=2))
        save(dict(name=name,description=s['description'],visibility='roles',roles=roles,widgets=widgets),'company');created.append(name)
    # Separate stock-only workspace preserves all previously customised healthcare layouts.
    if backend == 'ERP':
        name='CareMatrix — ERP Inventory and Procurement'
        if name not in existing:
            widgets=[dict(type='shortcut',title=n,route='#/app/'+n,width=1) for n in ERP_DOCS if host.registry.exists(n)]
            widgets += [dict(type='shortcut',title=n,route='#/report/'+n,width=2) for n in reports(backend,check_user=False)]
            save(dict(name=name,description='Native ERP transactions and reports. ERP access permissions apply; filter to the hospital warehouse or item.',visibility='roles',roles=['System Manager','Inventory Manager','Storekeeper','Finance Manager','Auditor','Pharmacist'],widgets=widgets),'company');created.append(name)
    return created
