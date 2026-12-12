from velora import get_list


def _legacy_execute(filters=None):
    filters = filters or {}
    fields = [{'fieldname': 'batch_status', 'label': 'Batch Status', 'fieldtype': 'Data'}, {'fieldname': 'device_identifier', 'label': 'Device Identifier', 'fieldtype': 'Data'}]
    rows = get_list('Mobile Field Sync Batch', fields=['batch_status', 'device_identifier'], limit=500)
    return fields, rows


def execute(filters=None):
    from energyone.services.native_reports import adapt_result
    return adapt_result('Mobile Field Capture Sync Status', _legacy_execute(filters))
