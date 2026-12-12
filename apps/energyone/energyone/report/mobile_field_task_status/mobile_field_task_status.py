from velora import get_list


def _legacy_execute(filters=None):
    filters = filters or {}
    fields = [{'fieldname': 'task_type', 'label': 'Task Type', 'fieldtype': 'Data'}, {'fieldname': 'task_status', 'label': 'Task Status', 'fieldtype': 'Data'}, {'fieldname': 'priority', 'label': 'Priority', 'fieldtype': 'Data'}, {'fieldname': 'facility', 'label': 'Facility', 'fieldtype': 'Data'}]
    rows = get_list('Mobile Field Operations Task', fields=['task_type', 'task_status', 'priority', 'facility'], limit=500)
    return fields, rows


def execute(filters=None):
    from energyone.services.native_reports import adapt_result
    return adapt_result('Mobile Field Task Status', _legacy_execute(filters))
