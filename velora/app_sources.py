"""One vocabulary for apps: where each installed app comes from, whether a newer version exists, and how to update it.

An app reaches a server in one of two ways: `pip install git+https://…` (the code lives in the Python environment) or a git clone in the
workspace's apps/ folder. Either way the same four words apply (install, update, reinstall, uninstall) and this module is what they all
use to find the app's source. The source is remembered in config/app_sources.json WITHOUT any credential: a token is read from the
environment (VELORA_GIT_TOKEN or GITHUB_TOKEN) at the moment it is needed and is never written to disk, a log or a job file.

    {"velora_fxone": {"spec": "git+https://github.com/owner/fxone.git@main", "commit": "<sha at install>", "version": "1.0.0"}}
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path

from .workspace import Workspace, WorkspaceError

_CRED = re.compile(r"(https?://)[^/@\s]+@")
_NAME = re.compile(r"^[a-z][a-z0-9_]{1,62}$")


def registry_path(ws: Workspace) -> Path:
    return Path(ws.root) / "config" / "app_sources.json"


def load(ws: Workspace) -> dict:
    try:
        data = json.loads(registry_path(ws).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(ws: Workspace, data: dict) -> None:
    p = registry_path(ws)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(p)


def redact(text: str) -> str:
    """Remove any `user:token@` from a URL, so a pasted credential can never be stored or shown."""
    return _CRED.sub(r"\1", text or "")


def normalise_spec(source: str, *, subdirectory: str = "", ref: str = "") -> str:
    """A pip requirement for a git source: `git+https://host/owner/repo.git[@ref][#subdirectory=dir]`. Credentials are stripped."""
    s = redact(source.strip())
    if not s:
        raise WorkspaceError("Give the app's source: a git URL such as https://github.com/owner/repo.git")
    if not s.startswith("git+"):
        if not re.match(r"^(https?|ssh)://", s):
            raise WorkspaceError(f"{source!r} is not a git URL")
        s = "git+" + s
    base, _, frag = s.partition("#")
    if ref and "@" not in base.split("://", 1)[1].split("/", 1)[-1]:
        base += f"@{ref}"
    if subdirectory and "subdirectory=" not in frag:
        frag = (frag + "&" if frag else "") + f"subdirectory={subdirectory}"
    return base + (f"#{frag}" if frag else "")


def split_spec(spec: str) -> tuple[str, str, str]:
    """(repository URL, ref, subdirectory) of a git requirement."""
    base, _, frag = spec.partition("#")
    url = base[4:] if base.startswith("git+") else base
    ref = ""
    head, sep, tail = url.rpartition("@")
    if sep and "/" not in tail and "://" in head:
        url, ref = head, tail
    sub = next((p.split("=", 1)[1] for p in frag.split("&") if p.startswith("subdirectory=")), "")
    return url, ref, sub


def remember(ws: Workspace, app: str, spec: str, *, commit: str = "", version: str = "") -> dict:
    if not _NAME.match(app):
        raise WorkspaceError(f"{app!r} is not a valid app name")
    data = load(ws)
    entry = {"spec": normalise_spec(spec), "commit": commit, "version": version or installed_version(app) or ""}
    data[app] = entry
    _save(ws, data)
    return entry


def forget(ws: Workspace, app: str) -> None:
    data = load(ws)
    if data.pop(app, None) is not None:
        _save(ws, data)


def installed_version(app: str) -> str | None:
    for dist in {app, app.replace("_", "-")}:
        try:
            return metadata.version(dist)
        except metadata.PackageNotFoundError:
            continue
    return None


def git_env() -> dict:
    """The environment for a git/pip call: the token (if any) is supplied through git's own settings, never on a command line."""
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    token = (env.get("VELORA_GIT_TOKEN") or env.get("GITHUB_TOKEN") or "").strip()
    if token:
        try:
            n = int(env.get("GIT_CONFIG_COUNT") or 0)              # keep whatever git settings the server already provides
        except ValueError:
            n = 0
        env.update({"GIT_CONFIG_COUNT": str(n + 1), f"GIT_CONFIG_KEY_{n}": "url.https://x-access-token:%s@github.com/.insteadOf" % token, f"GIT_CONFIG_VALUE_{n}": "https://github.com/"})
    return env


def _run(cmd: list[str], timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=git_env())


def remote_commit(spec: str, runner=_run) -> str | None:
    """The commit the source's branch (or tag) points to right now, or None when it cannot be reached."""
    url, ref, _ = split_spec(spec)
    r = runner(["git", "ls-remote", url, ref or "HEAD"], 60)
    if r.returncode != 0:
        return None
    line = (r.stdout or "").strip().splitlines()
    return line[0].split()[0] if line else None


def check(ws: Workspace, runner=_run) -> list[dict]:
    """Every app Velora knows the source of: installed version, source, and whether the source has moved on since it was installed."""
    rows = []
    for app, e in sorted(load(ws).items()):
        latest = remote_commit(e["spec"], runner)
        known = e.get("commit") or ""
        rows.append({"app": app, "version": installed_version(app) or e.get("version", ""), "source": split_spec(e["spec"])[0], "spec": e["spec"], "reachable": latest is not None,
                     "installed_commit": known[:10], "latest_commit": (latest or "")[:10],
                     "update_available": bool(latest) and bool(known) and latest != known, "unknown_baseline": bool(latest) and not known})
    return rows


def update_plan(ws: Workspace, apps: list[str] | None = None, runner=_run) -> list[dict]:
    rows = check(ws, runner)
    if apps:
        missing = [a for a in apps if a not in {r["app"] for r in rows}]
        if missing:
            raise WorkspaceError(f"No source is recorded for {', '.join(missing)}. Tell Velora where it comes from once:  velora app source {missing[0]} <git URL>")
        return [r for r in rows if r["app"] in apps]
    return [r for r in rows if r["update_available"]]


def pip_command(spec: str, *, force: bool = True) -> list[str]:
    return [sys.executable, "-m", "pip", "install", "--no-deps", "--disable-pip-version-check", *(["--force-reinstall"] if force else []), spec]


def reinstall(ws: Workspace, app: str, *, log=print, runner=_run) -> dict:
    """Fetch the app's code again from its recorded source (the same step for `update` and `reinstall`). Does not touch any database."""
    e = load(ws).get(app)
    if not e:
        raise WorkspaceError(f"No source is recorded for {app}. Tell Velora where it comes from once:  velora app source {app} <git URL>")
    before = installed_version(app)
    log(f"Fetching {app} from {split_spec(e['spec'])[0]} ...")
    r = runner(pip_command(e["spec"]), 1800)
    if r.returncode != 0:
        tail = redact("\n".join(((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-6:]))
        raise WorkspaceError(f"Could not fetch {app}: {tail}")
    commit = remote_commit(e["spec"], runner) or e.get("commit", "")
    remember(ws, app, e["spec"], commit=commit, version=installed_version(app) or "")
    return {"app": app, "from": before, "to": installed_version(app), "commit": commit[:10]}
