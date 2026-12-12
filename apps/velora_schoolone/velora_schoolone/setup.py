"""Install the role catalogue in the existing company migration transaction."""
from datetime import datetime, timezone
from sqlalchemy import select, insert
from velora import db
from velora.db.system import role_definition
from velora.permissions import get_session

def ensure_roles():
    # The normal role administration API opens its own connection, which would
    # deadlock an install transaction on SQLite. Use the framework role table
    # in the current transaction; do not overwrite existing company decisions.
    with db.transaction() as conn:
        existing = set(conn.execute(select(role_definition.c.name)).scalars())
        for role in ('SchoolOne Administrator','SchoolOne Parent','SchoolOne Student','SchoolOne Teacher','SchoolOne Applicant'):
            if role not in existing:
                conn.execute(insert(role_definition).values(name=role, description='SchoolOne foundation access', is_system=False, is_active=True, created_by=get_session().user, created_on=datetime.now(timezone.utc).replace(tzinfo=None)))
