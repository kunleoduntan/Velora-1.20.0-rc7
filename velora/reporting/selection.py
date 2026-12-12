"""Shared scalar/list report filter helpers. Selection is OR within a field, AND across fields."""
def values(value):
    return list(value) if isinstance(value, (list, tuple)) else [value] if value not in (None, "") else []

def matches(actual, selected):
    return not selected or actual in values(selected)

def condition(column, selected):
    return column.in_(values(selected))

def clause(field, selected):
    return [field, "in", values(selected)]

def readable(value):
    return ", ".join(map(str, values(value))) or "All"
