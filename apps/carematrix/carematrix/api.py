"""Imports every CareMatrix module so each @host.whitelist() function is registered (controllers are otherwise imported lazily, on first use)."""
import importlib
import os

import carematrix

_SKIP = {"carematrix.api", "carematrix.api_routes"}


def load_all():
    root = os.path.dirname(carematrix.__file__)
    base = os.path.dirname(root)
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "tests")]
        for f in files:
            if f.endswith(".py") and f != "__init__.py":
                name = os.path.relpath(os.path.join(dirpath, f[:-3]), base).replace(os.sep, ".")
                if name not in _SKIP:
                    importlib.import_module(name)
    from carematrix import host
    return host.whitelisted
