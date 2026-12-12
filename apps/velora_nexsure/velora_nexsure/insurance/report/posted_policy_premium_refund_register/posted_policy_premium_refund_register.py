from velora_nexsure.operational_reports import posted_payments

def execute(filters):
    return posted_payments(filters, 'Policy Premium Refund', 'Posted Policy Premium Refund Register', 'refund_amount', 'policy_contract')
