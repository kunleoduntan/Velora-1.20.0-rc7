#!/usr/bin/env python3
"""Read-only readiness checks before a release build; never run destructive tests here."""
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def postgres_url():
    from sqlalchemy.engine import make_url
    raw = os.environ.get('VELORA_ERP_TEST_PG_URL', '')
    if not raw or os.environ.get('VELORA_ALLOW_DISPOSABLE_DB_TESTS') != 'YES':
        raise ValueError('Set VELORA_ERP_TEST_PG_URL and VELORA_ALLOW_DISPOSABLE_DB_TESTS=YES for a dedicated disposable QA database.')
    try:
        url = make_url(raw)
    except Exception:
        raise ValueError('Invalid PostgreSQL test URL.') from None
    if url.get_backend_name() != 'postgresql' or not (url.database or '').startswith('velora_qa_'):
        raise ValueError('QA database must be PostgreSQL and named velora_qa_*.')
    if url.drivername != 'postgresql+psycopg':
        raise ValueError('Use the explicit postgresql+psycopg:// URL for the supported psycopg 3 driver.')
    return url


def check_postgres():
    from sqlalchemy import create_engine, text
    url = postgres_url()
    engine = None
    try:
        engine = create_engine(url, connect_args={'connect_timeout': 5})
        with engine.connect() as conn:
            row = conn.execute(text('''SELECT current_database() AS db, current_user AS username,
                r.rolsuper, r.rolcreatedb, r.rolcreaterole, d.datdba = r.oid AS owns_database,
                current_schema() AS schema
                FROM pg_roles r JOIN pg_database d ON d.datname = current_database()
                WHERE r.rolname = current_user''')).mappings().one()
            if row['db'] != url.database or not row['owns_database'] or any(row[k] for k in ('rolsuper','rolcreatedb','rolcreaterole')) or row['schema'] != 'public':
                raise ValueError('Use a dedicated non-superuser QA database owner without CREATEDB/CREATEROLE and with public as current schema.')
            count = conn.execute(text('''SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_%'
                AND c.relkind IN ('r','p','v','m','f','S')''')).scalar_one()
            if count:
                raise ValueError('QA database is not empty; create a fresh disposable database.')
    except ValueError:
        raise
    except Exception:
        raise ValueError('PostgreSQL QA connection or safety check failed. Check the driver, credentials and database privileges.') from None
    finally:
        if engine is not None:
            engine.dispose()


def main():
    failures = []
    for cmd in ('node','npm'):
        if not shutil.which(cmd): failures.append(f'{cmd} is not installed.')
    for mod in ('sqlalchemy','pytest','httpx','playwright','pypdf','openpyxl','psycopg','reportlab'):
        if importlib.util.find_spec(mod) is None: failures.append(f'Python dependency missing: {mod}')
    if shutil.which('npm'):
        offline = os.environ.get('VELORA_NPM_OFFLINE') == '1'
        cmd = [sys.executable, str(ROOT/'scripts/npm_cache_audit.py')] if offline else ['npm','ping','--fetch-retries=0','--fetch-timeout=10000']
        try:
            result = subprocess.run(cmd,cwd=ROOT/'frontend',stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
            if result.returncode: failures.append('Offline npm cache incomplete (index check).' if offline else 'npm registry ping failed; verify DNS/network or use a complete offline cache.')
        except subprocess.TimeoutExpired:
            failures.append('npm prerequisite check timed out.')
    try:
        postgres_url()
        if importlib.util.find_spec('psycopg') is not None: check_postgres()
    except ValueError as exc: failures.append(str(exc))
    if importlib.util.find_spec('playwright') is not None:
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                path = os.environ.get('CHROMIUM_PATH') or p.chromium.executable_path
                if not Path(path).is_file(): failures.append('Chromium executable not found; install Playwright Chromium or set CHROMIUM_PATH.')
        except Exception: failures.append('Playwright browser prerequisite check failed.')
    if failures:
        for message in failures: print('[BLOCKED] '+message, file=sys.stderr)
        return 1
    print('Qualification prerequisites passed. Actual installation, browser and database tests still required.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
