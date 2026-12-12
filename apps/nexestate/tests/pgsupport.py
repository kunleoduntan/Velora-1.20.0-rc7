"""Run the NexEstate tests on PostgreSQL too when VELORA_TEST_PG_URL is set (the database is wiped before each test)."""
import os


def db_url(tmp_path):
    url = os.environ.get('VELORA_TEST_PG_URL')
    if not url:
        return f'sqlite:///{tmp_path}/t.db'
    from sqlalchemy import create_engine, text
    e = create_engine(url)
    with e.begin() as c:
        c.execute(text('DROP SCHEMA public CASCADE')); c.execute(text('CREATE SCHEMA public'))
    e.dispose()
    return url
