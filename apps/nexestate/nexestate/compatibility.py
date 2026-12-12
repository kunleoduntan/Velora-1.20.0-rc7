"""Minimum framework interface checks, independent of application release numbers."""
from importlib import import_module

_REQUIRED = {
    'velora': ('Document', 'get_doc', 'new_doc', 'get_list', 'throw', 'session_as'),
    'velora.db': ('transaction', 'conn'),
    'velora.db.tables': ('get_table',),
    'velora.reporting.runner': ('run_report',),
    'velora.reporting.excel': ('report_to_xlsx',),
    'velora.app_runtime': ('call_lifecycle_hook',),
}


def require_framework():
    """Fail closed at native install/migrate if a required interface is missing.

    Presence is a minimum check, not proof of semantic compatibility. Qualify
    every deployment combination before production use.
    """
    missing = []
    for module, names in _REQUIRED.items():
        try:
            obj = import_module(module)
        except ImportError:
            missing.append(module)
            continue
        missing.extend(f'{module}.{name}' for name in names
                       if not callable(getattr(obj, name, None)))
    try:
        registry = import_module('velora.meta.registry').Registry
        missing.extend(f'velora.meta.registry.Registry.{name}' for name in
                       ('exists', 'get', 'controller_for') if not callable(getattr(registry, name, None)))
    except (ImportError, AttributeError):
        missing.append('velora.meta.registry.Registry')
    if missing:
        raise RuntimeError('NexEstate requires compatible Velora interfaces: ' + ', '.join(missing))
