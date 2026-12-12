import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]

def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT/'scripts'/f'{name}.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); return module

p = load('qualification_prerequisites')
d = load('publish_qualified_desk')

@pytest.mark.parametrize('url,consent', [('postgresql://u:p@localhost/production','YES'),('sqlite:///velora_qa_a','YES'),('postgresql://u:p@localhost/velora_qa_a','NO'),('invalid','YES')])
def test_bad_qa_targets_rejected(monkeypatch,url,consent):
    monkeypatch.setenv('VELORA_ERP_TEST_PG_URL',url); monkeypatch.setenv('VELORA_ALLOW_DISPOSABLE_DB_TESTS',consent)
    with pytest.raises(ValueError): p.postgres_url()

def test_valid_qa_target(monkeypatch):
    monkeypatch.setenv('VELORA_ERP_TEST_PG_URL','postgresql+psycopg://u:p@localhost/velora_qa_test'); monkeypatch.setenv('VELORA_ALLOW_DISPOSABLE_DB_TESTS','YES')
    assert p.postgres_url().database == 'velora_qa_test'

def setup_dirs(tmp_path):
    dist=tmp_path/'dist'; desk=tmp_path/'desk'; dist.mkdir(); desk.mkdir(); (dist/'assets').mkdir()
    (dist/'index.html').write_text('new'); (dist/'manifest.json').write_text('{}'); (dist/'assets/a.js').write_text('new js'); (desk/'index.html').write_text('old')
    return dist, desk

def test_publish_verified_files(tmp_path):
    dist,desk=setup_dirs(tmp_path); assert d.publish(dist,desk)==d.hashes(dist)==d.hashes(desk)

def test_invalid_bundle_preserves_old_desk(tmp_path):
    dist,desk=setup_dirs(tmp_path); (dist/'manifest.json').unlink()
    with pytest.raises(ValueError): d.publish(dist,desk)
    assert (desk/'index.html').read_text()=='old'

def test_bad_staged_copy_preserves_old_desk(tmp_path,monkeypatch):
    dist,desk=setup_dirs(tmp_path); real=d.shutil.copytree
    def corrupt(source,target,*args,**kwargs):
        result=real(source,target,*args,**kwargs)
        if Path(target).name=='new': (Path(target)/'assets/a.js').write_text('corrupt')
        return result
    monkeypatch.setattr(d.shutil,'copytree',corrupt)
    with pytest.raises(RuntimeError): d.publish(dist,desk)
    assert (desk/'index.html').read_text()=='old'

def test_failed_published_verification_restores_old_desk(tmp_path,monkeypatch):
    dist,desk=setup_dirs(tmp_path); real=d.hashes
    def corrupt(path): return {} if path==desk else real(path)
    monkeypatch.setattr(d,'hashes',corrupt)
    with pytest.raises(RuntimeError): d.publish(dist,desk)
    assert (desk/'index.html').read_text()=='old'
