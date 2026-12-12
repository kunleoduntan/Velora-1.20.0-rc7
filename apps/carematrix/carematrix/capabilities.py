"""The things a person may be allowed to do that need a decision about WHO: one list, the default roles seeded into CareMatrix Settings at install.

Nothing here is consulted at run time except as the starting content of the editable table (Settings > Roles & Approvals). A hospital that names its
roles differently, or wants a different person to approve, changes the table; no code is touched.
"""
CAPABILITIES = {
    "discount.approve": ("Approve a discount above the limit in settings", ["Billing Officer", "Hospital Administrator"]),
    "verification.override": ("Approve an insurance verification override", ["HMO Officer", "Billing Officer", "Hospital Administrator"]),
    "deposit.waive": ("Approve a deposit waiver (admission or appointment)", ["Billing Officer", "Hospital Administrator", "Medical Director"]),
    "appointment.overbook": ("Approve an overbooked appointment", ["Doctor", "Consultant", "Hospital Administrator", "Medical Director"]),
    "claims.approve": ("Approve and submit an HMO claim batch", ["HMO Officer", "Billing Officer", "Hospital Administrator"]),
    "protocol.approve": ("Approve a treatment protocol", ["Medical Director", "Consultant", "Hospital Administrator"]),
    "pharmacy.dispense": ("Dispense medicines and act on pharmacy orders", ["Pharmacist"]),
        "lab.equipment": ("Maintain laboratory equipment and calibration", ["Laboratory Scientist", "Biomedical Engineer", "Hospital Administrator"]),
    "radiology.report": ("Write radiology reports", ["Doctor", "Consultant", "Radiographer", "Hospital Administrator"]),
    "radiology.acknowledge": ("Acknowledge a critical imaging finding", ["Doctor", "Consultant", "Hospital Administrator"]),
    "emergency.clinician": ("Act as an emergency clinician (triage, disposition, Code Blue)", ["Doctor", "Consultant", "Nurse", "Midwife"]),
    "refill.review": ("Review prescription refill requests", ["Doctor", "Consultant"]),
    "certificate.statutory": ("Sign statutory medical certificates", ["Consultant", "Medical Director"]),
    "folio.sensitive": ("Request restricted sensitive folio access with an audited reason", []),
    "folio.custodian": ("Open any patient's health folio as records custodian (logged)", ["Medical Records Officer"]),
    "pacs.manage": ("Manage the PACS transfer log", ["Hospital Administrator", "Radiographer"]),
    "lab.acknowledge": ("Acknowledge a critical laboratory result", ["Doctor", "Consultant", "Laboratory Scientist", "Hospital Administrator"]),
    # Who works a queue on My Work (the list of documents waiting for a person). "work.all" sees every queue.
    "work.all": ("See every queue on My Work", ["Hospital Administrator", "Medical Director"]),
    "work.nursing": ("Work the ward queues (doses, discharges, consents)", ["Nurse", "Midwife"]),
    "work.lab": ("Work the laboratory queues (samples, results)", ["Laboratory Scientist"]),
    "work.theatre": ("Work the theatre queues (bookings, post-operative notes)", ["Theatre Staff", "Nurse"]),
    "work.reception": ("Work the front-desk queues (arrivals, appointments)", ["Receptionist"]),
    "work.stores": ("Approve and work store requests", ["Storekeeper", "Procurement Officer", "Hospital Administrator"]),
    # Who is TOLD (desk task or message). Same table, same editing; a hospital points each at the people it wants alerted.
    "notify.quality": ("Receive quality, QC-failure and audit alerts", ["Quality Assurance Officer"]),
    "notify.pharmacy": ("Receive pharmacy and medication-stock alerts", ["Pharmacist"]),
    "notify.executive": ("Receive serious-event alerts (leadership)", ["Medical Director", "Hospital Administrator"]),
    "notify.regulatory": ("Receive regulatory-reporting alerts", ["Quality Assurance Officer", "Medical Director"]),
    "notify.hmo": ("Receive insurer authorisation and claim tasks", ["HMO Officer"]),
    "notify.billing": ("Receive billing and invoice-exception tasks", ["Billing Officer"]),
}

# The roles a hospital starts with (created in the company's role administration; the table above decides what each may do).
ROLES = {
    "Hospital Administrator": "Runs the hospital's administration and facilities.",
    "Medical Director": "Clinical oversight, protocols and quality.",
    "Consultant": "Senior clinician.", "Doctor": "Clinician who consults, prescribes and orders.",
    "Nurse": "Ward, triage and theatre nursing.", "Midwife": "Maternity care.",
    "Pharmacist": "Dispensing and medication stock.", "Laboratory Scientist": "Laboratory work and result release.",
    "Radiographer": "Imaging studies.", "Theatre Staff": "Operating theatre team.",
    "Medical Records Officer": "Custodian of patient records.", "Receptionist": "Front desk, registration and appointments.",
    "Cashier": "Takes payments.", "Billing Officer": "Hospital billing.", "HMO Officer": "Insurer authorisations and claims.",
    "Procurement Officer": "Buys supplies.", "Storekeeper": "Stores and stock.", "Biomedical Engineer": "Medical equipment.",
    "Quality Assurance Officer": "Quality, incidents and audit.", "Internal Auditor": "Read-only assurance access.",
    "Patient Portal User": "A patient using the portal.",
}
