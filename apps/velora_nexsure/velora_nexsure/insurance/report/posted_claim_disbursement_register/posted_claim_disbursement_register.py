from velora_nexsure.operational_reports import posted_payments

def execute(filters):
    return posted_payments(filters, 'Claim Disbursement', 'Posted Claim Disbursement Register', 'settlement_amount', 'claim_admission')
