"""Online update detection: source rules, reading a remote version, the saved answer, and the download step of the update job."""
import io
import subprocess
import time
import zipfile
from pathlib import Path

import pytest

from velora.exceptions import ValidationError
from velora.upgrade import dropfolder as drop
from velora.upgrade import online


class WS:
    def __init__(self, root, update=None):
        self.root = Path(root)
        self._cfg = {"update": update or {}}

    def common_config(self):
        return self._cfg

    def update_config(self, **kw):
        self._cfg.update(kw)

    def apps(self):
        return []


GOOD = {"package": "broker", "url": "https://github.com/kunleoduntan/broker-suite.git", "ref": "main", "subdirectory": "broker"}


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": __import__("os").environ["PATH"], "HOME": str(cwd)})


def make_repo(tmp_path, version="1.0.0a8", dynamic=False):
    repo = tmp_path / "remote"
    app = repo / "broker"
    (app / "broker").mkdir(parents=True)
    if dynamic:
        (app / "pyproject.toml").write_text('[project]\nname="broker"\ndynamic=["version"]\n[tool.setuptools.dynamic]\nversion={attr="broker.__version__"}\n')
        (app / "broker" / "__init__.py").write_text(f'__version__ = "{version}"\n')
    else:
        (app / "pyproject.toml").write_text(f'[project]\nname = "broker"\nversion = "{version}"\n')
        (app / "broker" / "__init__.py").write_text("")
    (repo / "other.txt").write_text("not part of the app")
    git("init", "-q", "-b", "main", cwd=repo)
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "v", cwd=repo)
    return repo


def test_a_source_is_checked_before_it_is_stored(tmp_path):
    ws = WS(tmp_path)
    assert online.save_sources(ws, [GOOD])[0]["ref"] == "main"
    bad = [
        {**GOOD, "url": "--upload-pack=touch /tmp/x"},                     # would be read as an option
        {**GOOD, "url": "http://github.com/a/b.git"},                       # not encrypted
        {**GOOD, "url": "https://user:secret@github.com/a/b.git"},          # a password in the address
        {**GOOD, "ref": "--orphan"},
        {**GOOD, "subdirectory": "../etc"},
        {**GOOD, "package": ""},
        {**GOOD, "token_env": "ghp_realtokenvalue123;rm"},                  # the NAME of a variable, never the token
    ]
    for source in bad:
        with pytest.raises(ValidationError):
            online.validate_source(source)
    with pytest.raises(ValidationError, match="listed twice"):
        online.save_sources(ws, [GOOD, {**GOOD, "package": "Broker"}])


def test_the_token_is_used_for_git_but_never_shown(tmp_path):
    s = {**GOOD, "token_env": "MY_TOKEN"}
    env = {"MY_TOKEN": "abc123secret"}
    assert online.authed_url(s, env) == "https://x-access-token:abc123secret@github.com/kunleoduntan/broker-suite.git"
    assert online.authed_url(GOOD, env) == GOOD["url"]
    assert "abc123secret" not in online.mask("fatal: https://x-access-token:abc123secret@github.com failed", s, env)


def test_the_remote_version_is_read_from_the_apps_own_folder(tmp_path):
    static = make_repo(tmp_path / "a")
    found = online.remote_version({"package": "broker", "url": f"file://{static}", "ref": "main", "subdirectory": "broker"})
    assert found["version"] == "1.0.0a8" and len(found["sha"]) == 40
    attr = make_repo(tmp_path / "b", version="2.5.0", dynamic=True)
    assert online.remote_version({"package": "broker", "url": f"file://{attr}", "ref": "main", "subdirectory": "broker"})["version"] == "2.5.0"
    with pytest.raises(RuntimeError):
        online.remote_version({"package": "broker", "url": f"file://{static}", "ref": "no-such-branch", "subdirectory": "broker"})


def test_check_saves_the_answer_and_state_reads_it_without_the_network(tmp_path, monkeypatch):
    ws = WS(tmp_path, {"sources": [GOOD, {**GOOD, "package": "velora_gone", "url": "https://github.com/x/y.git"}]})
    monkeypatch.setattr(online, "installed_version", lambda pkg: {"broker": "1.0.0a7"}.get(pkg))

    def reader(source):
        if source["package"] == "velora_gone":
            raise RuntimeError("repository not found")
        return {"version": "1.0.0a8", "sha": "f" * 40}

    assert online.state(ws)["stale"] is True and online.state(ws)["available"] == []
    out = online.check(ws, reader=reader)
    rows = {r["package"]: r for r in out["sources"]}
    assert rows["broker"]["available"] and rows["broker"]["installed"] == "1.0.0a7" and rows["broker"]["latest"] == "1.0.0a8"
    assert rows["velora_gone"]["error"] == "repository not found" and not rows["velora_gone"]["available"]
    assert out["available"] == ["broker"] and out["stale"] is False
    # a version that is already installed, or older, is not an update
    monkeypatch.setattr(online, "installed_version", lambda pkg: "1.0.0a8")
    assert online.state(ws)["available"] == []
    assert online.is_stale(None) and not online.is_stale(online._now()) and online.is_stale("2020-01-01T00:00:00+00:00")


def test_background_check_only_starts_when_there_is_something_to_check_and_it_is_old(tmp_path, monkeypatch):
    assert online.check_in_background(WS(tmp_path)) is False                  # no sources
    ws = WS(tmp_path, {"sources": [GOOD]})
    started = []
    monkeypatch.setattr(online, "check", lambda w: started.append(1))
    assert online.check_in_background(ws) is True
    time.sleep(0.1)
    assert started == [1]
    monkeypatch.setattr(online, "is_stale", lambda *a, **k: False)
    assert online.check_in_background(ws) is False                            # a fresh answer is left alone


def make_wheel(name, pkg, version):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(f"{pkg}-{version}.dist-info/METADATA", f"Metadata-Version: 2.1\nName: {pkg}\nVersion: {version}\n")
        z.writestr(f"{pkg}/__init__.py", "")
    return b.getvalue()


def test_the_update_job_downloads_first_then_installs_through_the_normal_steps(tmp_path, monkeypatch):
    ws = WS(tmp_path, {"sources": [GOOD]})
    monkeypatch.setattr(online, "installed_version", lambda pkg: "1.0.0a7" if pkg == "broker" else None)
    monkeypatch.setattr(drop, "installed_version", lambda pkg: "1.0.0a7" if pkg == "broker" else None)
    online.check(ws, reader=lambda s: {"version": "1.0.0a8", "sha": ""})
    assert online.state(ws)["available"] == ["broker"]
    jid = drop.start(ws, actor="a@b.c", spawn=lambda cmd: None, fetch=["broker"])
    job = drop.read_job(ws, jid)
    assert job["fetch"] == ["broker"] and "broker 1.0.0a7 -> 1.0.0a8" in job["plan"][0]

    def fake_pip(cmd):                                                          # what `pip wheel` would leave in the folder
        folder = Path(cmd[cmd.index("-w") + 1])
        (folder / "broker-1.0.0a8-py3-none-any.whl").write_bytes(make_wheel("x", "broker", "1.0.0a8"))
        return subprocess.CompletedProcess(cmd, 0, "Saved broker", "")

    real = online.fetch_wheels

    def wrapped(w, packages, log=lambda line: None, run=None):
        return real(w, packages, log=log, run=fake_pip)

    monkeypatch.setattr(online, "fetch_wheels", wrapped)
    seen = []
    out = drop.execute(ws, jid, runner=lambda job, cmd, label: seen.append(label))
    assert out["state"] == "done", out.get("error")
    assert [s["name"] for s in out["steps"]][0] == "Download updates" and out["steps"][0]["state"] == "done"
    assert seen == ["Check the update", "Maintenance mode on", "Install new code", "Upgrade databases", "Maintenance mode off"]
    assert out["files"] == ["broker-1.0.0a8-py3-none-any.whl"]


def test_a_failed_download_changes_nothing_and_never_enters_maintenance(tmp_path, monkeypatch):
    ws = WS(tmp_path, {"sources": [GOOD]})
    monkeypatch.setattr(online, "installed_version", lambda pkg: "1.0.0a7")
    online.check(ws, reader=lambda s: {"version": "1.0.0a8", "sha": ""})
    jid = drop.start(ws, spawn=lambda cmd: None, fetch=["broker"])
    monkeypatch.setattr(online, "fetch_wheels", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Could not build broker")))
    seen = []
    out = drop.execute(ws, jid, runner=lambda job, cmd, label: seen.append(label))
    assert out["state"] == "failed" and "Could not build broker" in out["error"] and seen == []
    assert any("Nothing was changed" in line for line in out["log"])


def test_pip_gets_the_folder_and_branch_of_the_source_and_logs_hide_the_token(tmp_path, monkeypatch):
    monkeypatch.setenv("BROKER_TOKEN", "tok_secret_9")
    ws = WS(tmp_path, {"sources": [{**GOOD, "token_env": "BROKER_TOKEN"}]})
    cmds, lines = [], []
    online.fetch_wheels(ws, ["broker"], log=lines.append, run=lambda cmd: cmds.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", ""))
    assert cmds[0][-1] == "git+https://x-access-token:tok_secret_9@github.com/kunleoduntan/broker-suite.git@main#subdirectory=broker"
    assert not any("tok_secret_9" in line for line in lines)
    with pytest.raises(RuntimeError, match="no update source"):
        online.fetch_wheels(ws, ["unknown_app"], run=lambda cmd: None)
