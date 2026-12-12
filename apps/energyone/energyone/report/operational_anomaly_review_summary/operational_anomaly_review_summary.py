from velora import get_list


def _legacy_execute(filters=None):
    filters = filters or {}
    fields = [{'fieldname': 'review_outcome', 'label': 'Review Outcome', 'fieldtype': 'Data'}, {'fieldname': 'reviewer', 'label': 'Reviewer', 'fieldtype': 'Data'}]
    rows = get_list('Operational Anomaly Review', fields=['review_outcome', 'reviewer'], limit=500)
    return fields, rows


def execute(filters=None):
    from energyone.services.native_reports import adapt_result
    return adapt_result('Operational Anomaly Review Summary', _legacy_execute(filters))
