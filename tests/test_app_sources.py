import subprocess
from types import SimpleNamespace

import pytest

from velora import app_sources as src
from velora.cli import _build_parser
from velora.workspace import Workspace, WorkspaceError


@pytest.fixture
def ws(tmp_path):
    return Workspace.create(tmp_path / "ws")


def fake(table):
    """A runner that answers git/pip calls from a table of {first words: (returncode, stdout)}."""
    calls = []

    def run(cmd, timeout=900):
        calls.append(cmd)
        for key, (rc, out) in table.items():
            if key in " ".join(cmd):
                return subprocess.CompletedProcess(cmd, rc, out, "")
        return subprocess.CompletedProcess(cmd, 1, "", "unexpected")
    run.calls = calls
    return run


def test_a_pasted_token_is_never_kept():
    spec = src.normalise_spec("https://ghp_SECRET123@github.com/o/r.git", subdirectory="apps/x", ref="main")
    assert "ghp_" not in spec and spec == "git+https://github.com/o/r.git@main#subdirectory=apps/x"
    assert src.split_spec(spec) == ("https://github.com/o/r.git", "main", "apps/x")
    assert "ghp_" not in src.redact("fatal: could not read from https://ghp_SECRET123@github.com/o/r.git")
    with pytest.raises(WorkspaceError):
        src.normalise_spec("not a url")


def test_the_token_reaches_git_only_through_the_environment(monkeypatch):
    monkeypatch.setenv("VELORA_GIT_TOKEN", "tok123")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1"); monkeypatch.setenv("GIT_CONFIG_KEY_0", "http.proxy"); monkeypatch.setenv("GIT_CONFIG_VALUE_0", "x")
    env = src.git_env()
    assert env["GIT_TERMINAL_PROMPT"] == "0" and env["GIT_CONFIG_COUNT"] == "2" and env["GIT_CONFIG_KEY_0"] == "http.proxy" and "tok123" in env["GIT_CONFIG_KEY_1"]
    monkeypatch.delenv("VELORA_GIT_TOKEN"); monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert "tok123" not in "".join(v for v in src.git_env().values())


def test_the_registry_holds_no_credential_and_round_trips(ws):
    src.remember(ws, "velora_fxone", "git+https://tok@github.com/o/fxone.git@main", commit="a" * 40, version="1.0.0")
    text = src.registry_path(ws).read_text()
    assert "tok@" not in text and src.load(ws)["velora_fxone"]["commit"] == "a" * 40
    src.forget(ws, "velora_fxone")
    assert src.load(ws) == {}


def test_check_reports_an_update_only_when_the_source_moved_and_unreachable_is_not_an_update(ws):
    src.remember(ws, "velora_fxone", "https://github.com/o/fxone.git", commit="a" * 40, version="1.0.0")
    moved = src.check(ws, fake({"ls-remote": (0, "b" * 40 + "\tHEAD\n")}))[0]
    assert moved["update_available"] and moved["reachable"]
    same = src.check(ws, fake({"ls-remote": (0, "a" * 40 + "\tHEAD\n")}))[0]
    assert not same["update_available"]
    down = src.check(ws, fake({"ls-remote": (128, "")}))[0]
    assert not down["update_available"] and not down["reachable"]


def test_update_plan_names_the_one_command_that_fixes_an_unknown_source(ws):
    with pytest.raises(WorkspaceError, match="velora app source"):
        src.update_plan(ws, ["velora_unknown"], fake({}))


def test_reinstall_fetches_again_and_records_the_new_commit(ws):
    src.remember(ws, "velora_fxone", "https://github.com/o/fxone.git", commit="a" * 40)
    run = fake({"pip install": (0, "ok"), "ls-remote": (0, "c" * 40 + "\tHEAD\n")})
    out = src.reinstall(ws, "velora_fxone", log=lambda m: None, runner=run)
    assert out["commit"] == "c" * 10 and src.load(ws)["velora_fxone"]["commit"] == "c" * 40
    assert any("--force-reinstall" in c and "--no-deps" in c for c in run.calls)
    bad = fake({"pip install": (1, "boom")})
    with pytest.raises(WorkspaceError, match="Could not fetch"):
        src.reinstall(ws, "velora_fxone", log=lambda m: None, runner=bad)


def test_every_app_verb_exists_with_the_same_shape():
    p = _build_parser()
    for argv in (["app", "install", "https://github.com/o/r.git", "--name", "velora_x"], ["app", "update"], ["app", "update", "a", "b"], ["app", "reinstall", "a"],
                 ["app", "uninstall", "a", "--yes"], ["app", "list"], ["app", "check"], ["app", "source", "a", "https://github.com/o/r.git"]):
        assert p.parse_args(argv).cmd == "app"
    assert p.parse_args(["install-app", "x"]).cmd == "install-app"           # the older words keep working
