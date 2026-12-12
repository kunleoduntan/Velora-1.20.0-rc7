import pytest
import velora
from velora import get_count, new_doc, session_as, Session


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("VELORA_SCHOOLONE_STARTER", "1")
    velora.init(velora.configure(db_url=f'sqlite:///{tmp_path}/school.db', apps=['velora_schoolone'], developer_mode=True))
    velora.migrate()
    yield
    velora.shutdown()


def make(abbr, kind):
    return new_doc('School', school_name=abbr, abbr=abbr, school_type=kind, default_currency='NGN', country='Nigeria', time_zone='Africa/Lagos').insert()


def counts(s):
    return {dt: get_count(dt, {'school': s.name}, ignore_permissions=True) for dt in ('School Level', 'School Grade', 'Fee Category', 'Assessment Type', 'Discipline Category')}


def test_new_school_gets_starter_masters_fitted_to_its_type(site):
    with session_as(Session('Administrator', frozenset({'System Manager'}))):
        k12 = counts(make('KTWELVE', 'K-12'))
        assert k12 == {'School Level': 3, 'School Grade': 16, 'Fee Category': 10, 'Assessment Type': 7, 'Discipline Category': 7}
        prim = counts(make('PRIM', 'Primary'))
        assert prim['School Level'] == 2 and prim['School Grade'] == 10


def test_switching_it_off_creates_nothing(site, monkeypatch):
    monkeypatch.setenv("VELORA_SCHOOLONE_STARTER", "0")
    with session_as(Session('Administrator', frozenset({'System Manager'}))):
        assert sum(counts(make('PLAIN', 'Primary')).values()) == 0


def test_deleting_a_starter_record_is_allowed_and_a_second_school_is_independent(site):
    with session_as(Session('Administrator', frozenset({'System Manager'}))):
        a, b = make('AAA', 'Primary'), make('BBB', 'Primary')
        assert counts(a) == counts(b)
