from velora import get_list


def _legacy_execute(filters=None):
    filters = filters or {}
    fields = [{'fieldname': 'facility', 'label': 'Facility', 'fieldtype': 'Data'}, {'fieldname': 'handover_status', 'label': 'Handover Status', 'fieldtype': 'Data'}]
    rows = get_list('Operational Control Centre Shift Handover', fields=['facility', 'handover_status'], limit=500)
    return fields, rows


def execute(filters=None):
    from energyone.services.native_reports import adapt_result
    return adapt_result('Operational Control Centre Shift Handover', _legacy_execute(filters))
