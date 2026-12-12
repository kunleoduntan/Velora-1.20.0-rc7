"""Run a helper inside a database transaction (joins the caller's when there is one)."""
from functools import wraps
from velora import db


def tx(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        with db.transaction():
            return fn(*a, **kw)
    return wrapper
