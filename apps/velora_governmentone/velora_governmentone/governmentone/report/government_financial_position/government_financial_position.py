from velora_governmentone.financial_statements import execute as statement

def execute(filters):
    return statement(filters, performance=False)
