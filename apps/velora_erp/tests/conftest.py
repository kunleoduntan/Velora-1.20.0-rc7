"""Run the ERP tests on PostgreSQL when VELORA_ERP_TEST_PG_URL is set (otherwise each test uses its own SQLite file).

With the variable set, every `velora.configure(db_url=...)` the tests make is pointed at that database, and the database is emptied
right after `velora.init()`, so every test starts from a clean slate exactly as it does on SQLite. Run serially (one process)."""
import os

import pytest

PG = os.environ.get("VELORA_ERP_TEST_PG_URL")


@pytest.fixture(scope="session", autouse=True)
def _disposable_postgres_only():
    if not PG:
        return
    # Direct pytest invocation must be as safe as the release gate. Never drop
    # tables in an arbitrary database just because a test URL was supplied.
    import sys
    from pathlib import Path
    scripts = Path(__file__).resolve().parents[3] / 'scripts'
    sys.path.insert(0, str(scripts))
    try:
        from qualification_prerequisites import check_postgres
        check_postgres()
    except (ValueError, ImportError) as exc:
        pytest.exit(f"Unsafe or unavailable PostgreSQL QA database: {exc}", returncode=2)
    finally:
        sys.path.remove(str(scripts))


@pytest.fixture(autouse=True)
def _erp_tests_on_postgres(monkeypatch):
    if not PG:
        yield
        return
    import velora
    from velora import db
    real_configure, real_init = velora.configure, velora.init

    def configure(*args, **kwargs):
        if str(kwargs.get("db_url", "")).startswith("sqlite"):
            kwargs["db_url"] = PG
        return real_configure(*args, **kwargs)

    def init(*args, **kwargs):
        out = real_init(*args, **kwargs)
        from sqlalchemy import MetaData, text
        from sqlalchemy.engine import make_url
        approved = make_url(PG)
        if db.get_engine().url != approved:
            raise RuntimeError('Refusing destructive fixture against an unapproved connection URL.')
        with db.transaction() as conn:
            actual = conn.execute(text('SELECT current_database(), current_user')).one()
            if tuple(actual) != (approved.database, approved.username):
                raise RuntimeError('Refusing destructive fixture against an unexpected database or role.')
            md = MetaData()
            md.reflect(conn)
            md.drop_all(conn)
        from velora.meta.registry import registry
        registry.load_company_doctypes([])
        return out

    monkeypatch.setattr(velora, "configure", configure)
    monkeypatch.setattr(velora, "init", init)
    yield


@pytest.fixture(autouse=True)
def _tests_build_their_own_chart(monkeypatch):
    """A new company gets the standard chart on install; most tests post to accounts they create themselves, so they start blank."""
    monkeypatch.setenv("VELORA_CHART", "blank")
