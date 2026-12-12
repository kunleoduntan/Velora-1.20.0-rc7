from velora import get_list


def _legacy_execute(filters=None):
    filters = filters or {}
    fields = [{'fieldname': 'event_type', 'label': 'Event Type', 'fieldtype': 'Data'}, {'fieldname': 'severity', 'label': 'Severity', 'fieldtype': 'Data'}, {'fieldname': 'facility', 'label': 'Facility', 'fieldtype': 'Data'}, {'fieldname': 'response_status', 'label': 'Response Status', 'fieldtype': 'Data'}]
    rows = get_list('Operational Control Centre Event', fields=['event_type', 'severity', 'facility', 'response_status'], limit=500)
    return fields, rows


def execute(filters=None):
    from energyone.services.native_reports import adapt_result
    return adapt_result('Operational Control Centre Event Summary', _legacy_execute(filters))
