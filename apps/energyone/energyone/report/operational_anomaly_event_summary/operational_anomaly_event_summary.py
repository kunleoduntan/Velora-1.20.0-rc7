from velora import get_list


def _legacy_execute(filters=None):
    filters = filters or {}
    fields = [{'fieldname': 'domain', 'label': 'Domain', 'fieldtype': 'Data'}, {'fieldname': 'severity', 'label': 'Severity', 'fieldtype': 'Data'}, {'fieldname': 'event_status', 'label': 'Event Status', 'fieldtype': 'Data'}, {'fieldname': 'facility', 'label': 'Facility', 'fieldtype': 'Data'}]
    rows = get_list('Operational Anomaly Event', fields=['domain', 'severity', 'event_status', 'facility'], limit=500)
    return fields, rows


def execute(filters=None):
    from energyone.services.native_reports import adapt_result
    return adapt_result('Operational Anomaly Event Summary', _legacy_execute(filters))
