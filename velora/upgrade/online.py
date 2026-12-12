"""Find out, without any manual step, that a newer version of an installed app exists online, and fetch it for the Update Centre.

Each app (and Velora itself) can have a SOURCE: a git address, a branch and, when the app lives in a folder of a bigger repository,
that folder. Example, the Broker kept in a folder of its own repository::

    {"package": "broker", "url": "https://github.com/kunleoduntan/broker-suite.git", "ref": "main", "subdirectory": "broker"}

What happens, in order:

    check()        reads the version written in the remote copy (a shallow, folder-only clone, a few hundred kilobytes) and compares it
                   with the version installed here. Nothing is installed. The answer is kept in <workspace>/updates/online.json.
    fetch_wheels() builds a wheel of each newer app into the Update Centre's drop folder.
                   From there the ordinary update procedure takes over (maintenance mode, backups, upgrade, rollback, restart).

Private repositories: put an access token in an environment variable on the server and name the variable in ``token_env``. The token is
never stored in the settings, never written to a log and is only used in the address handed to git and pip.

Run on a timer with ``python -m velora.upgrade.online <workspace>``; the Update Centre also checks by itself when it is opened and the
last check is old.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from ..exceptions import ValidationError
from .dropfolder import drop_dir, installed_version
from .versions import compare

STALE_AFTER_HOURS = 6
MAX_SOURCES = 50
_URL_RE = re.compile(r"^(https://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+|ssh://[A-Za-z0-9._~:/@%-]+|git@[A-Za-z0-9.-]+:[A-Za-z0-9._~/-]+)$")
_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
_SUB_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*$")
_PKG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_ENV_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_VERSION_LINE = re.compile(r"""^\s*version\s*=\s*["']([^"']+)["']""", re.M)
_DUNDER_VERSION = re.compile(r"""__version__\s*=\s*["']([^"']+)["']""")
_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "_", name).lower()


# ---- settings ------------------------------------------------------------------------------------------------------------
def validate_source(raw: dict) -> dict:
    """One source, checked. Anything that could be read as a command-line option, or is not a plain git address, is refused."""
    package = str(raw.get("package") or "").strip()
    url = str(raw.get("url") or "").strip()
    ref = str(raw.get("ref") or "main").strip()
    sub = str(raw.get("subdirectory") or "").strip().strip("/")
    token_env = str(raw.get("token_env") or "").strip()
    if not _PKG_RE.match(package):
        raise ValidationError("Give the package name, for example broker or velora_nexsure.")
    if not _URL_RE.match(url):
        raise ValidationError("The address must start with https:// (or ssh://, or git@host:), for example https://github.com/your-name/your-repo.git")
    if not _REF_RE.match(ref) or ".." in ref:
        raise ValidationError("The branch or tag may only contain letters, digits, dot, dash, underscore and slash.")
    if sub and (not _SUB_RE.match(sub) or ".." in sub):
        raise ValidationError("The folder inside the repository may only contain letters, digits, dot, dash, underscore and slash.")
    if token_env and not _ENV_RE.match(token_env):
        raise ValidationError("The token variable must be the NAME of an environment variable, not the token itself.")
    if "@" in url.split("//", 1)[-1].split("/", 1)[0] and url.startswith("https://"):
        raise ValidationError("Do not put a password or token in the address. Name an environment variable in the token field instead.")
    return {"package": package, "url": url, "ref": ref, "subdirectory": sub, "token_env": token_env}


def list_sources(ws) -> list[dict]:
    return [s for s in (ws.common_config().get("update", {}).get("sources") or []) if isinstance(s, dict)]


def save_sources(ws, sources: list[dict]) -> list[dict]:
    if len(sources) > MAX_SOURCES:
        raise ValidationError(f"At most {MAX_SOURCES} sources.")
    clean, seen = [], set()
    for raw in sources:
        s = validate_source(raw)
        key = _norm(s["package"])
        if key in seen:
            raise ValidationError(f"{s['package']} is listed twice.")
        seen.add(key)
        clean.append(s)
    ws.update_config(update={**ws.common_config().get("update", {}), "sources": clean})
    return clean


# ---- talking to git -------------------------------------------------------------------------------------------------------
def authed_url(source: dict, env=None) -> str:
    """The address with the token in it (https only). Used for git and pip, never shown or stored."""
    env = os.environ if env is None else env
    url, name = source["url"], source.get("token_env")
    token = env.get(name, "") if name else ""
    if token and url.startswith("https://"):
        return "https://x-access-token:" + token + "@" + url[len("https://"):]
    return url


def mask(text: str, source: dict, env=None) -> str:
    env = os.environ if env is None else env
    token = env.get(source.get("token_env") or "", "")
    return text.replace(token, "****") if token else text


def _git(args: list[str], cwd: Path | None = None, timeout: int = 180) -> subprocess.CompletedProcess:
    environment = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout, env=environment)


def read_version(root: Path, package: str) -> str | None:
    """The version of the app found in a checked-out folder: pyproject.toml, or the package's own __version__."""
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        text = pyproject.read_text(encoding="utf-8", errors="replace")
        static = None
        try:
            try:
                import tomllib
            except ModuleNotFoundError:                                     # Python 3.10
                import tomli as tomllib                                      # type: ignore[no-redef]
            project = tomllib.loads(text).get("project", {})
            if project.get("version"):
                static = str(project["version"])
        except Exception:                                                    # noqa: BLE001 - a malformed file falls back to the plain search
            m = _VERSION_LINE.search(text)
            static = m.group(1) if m else None
        if static:
            return static
    for candidate in (root / _norm(package) / "__init__.py", root / package / "__init__.py", root / package.replace("-", "_") / "__init__.py"):
        if candidate.is_file():
            m = _DUNDER_VERSION.search(candidate.read_text(encoding="utf-8", errors="replace"))
            if m:
                return m.group(1)
    return None


def remote_version(source: dict) -> dict:
    """{"version", "sha"} of the remote copy. Only the app's own folder is downloaded when the server supports it."""
    url, ref, sub = authed_url(source), source["ref"], source.get("subdirectory", "")
    with tempfile.TemporaryDirectory(prefix="velora-check-") as tmp:
        target = Path(tmp) / "repo"
        base = ["clone", "--depth", "1", "--branch", ref]
        attempts = ([base + ["--filter=blob:none", "--sparse"]] if sub else []) + [base]
        done = None
        for extra in attempts:
            done = _git(extra + ["--", url, str(target)])
            if done.returncode == 0:
                break
            if target.exists():
                import shutil
                shutil.rmtree(target, ignore_errors=True)
        if not done or done.returncode:
            lines = (done.stderr if done else "git is not available").strip().splitlines()
            raise RuntimeError(mask(lines[-1] if lines else "could not read the repository", source))
        if sub:
            _git(["sparse-checkout", "set", "--", sub], cwd=target)       # no-op after a full clone
        sha = _git(["rev-parse", "HEAD"], cwd=target).stdout.strip()
        root = target / sub if sub else target
        version = read_version(root, source["package"])
        if not version:
            raise RuntimeError(f"No version found in {sub or 'the repository'} (pyproject.toml or {source['package']}/__init__.py).")
        return {"version": version, "sha": sha}


# ---- the check ------------------------------------------------------------------------------------------------------------
def _state_file(ws) -> Path:
    return drop_dir(ws) / "online.json"


def state(ws) -> dict:
    """What the last check found. Reads a file only; never touches the network."""
    sources = list_sources(ws)
    saved = {}
    try:
        saved = json.loads(_state_file(ws).read_text())
    except (OSError, ValueError):
        pass
    found = {_norm(r["package"]): r for r in saved.get("results", [])}
    rows = []
    for s in sources:
        r = found.get(_norm(s["package"]), {})
        have = installed_version(s["package"])
        latest = r.get("latest")
        rows.append({"package": s["package"], "url": s["url"], "ref": s["ref"], "subdirectory": s.get("subdirectory", ""), "token_env": s.get("token_env", ""),
                     "installed": have, "latest": latest, "error": r.get("error", ""), "checked_at": r.get("checked_at"),
                     "available": bool(latest and (have is None or compare(latest, have) > 0))})
    return {"sources": rows, "checked_at": saved.get("checked_at"), "available": [r["package"] for r in rows if r["available"]], "stale": is_stale(saved.get("checked_at"))}


def is_stale(checked_at: str | None, hours: float = STALE_AFTER_HOURS, now: float | None = None) -> bool:
    if not checked_at:
        return True
    try:
        then = datetime.fromisoformat(checked_at).timestamp()
    except ValueError:
        return True
    return (now if now is not None else time.time()) - then > hours * 3600


def check(ws, *, reader=remote_version) -> dict:
    """Look at every source now and remember the answer. A source that cannot be reached is reported, not fatal."""
    with _lock:
        results = []
        for s in list_sources(ws):
            row = {"package": s["package"], "checked_at": _now()}
            try:
                found = reader(s)
                row.update(latest=found["version"], sha=found.get("sha", ""))
            except Exception as exc:                                         # noqa: BLE001
                row["error"] = mask(str(exc), s)[:300]
            results.append(row)
        doc = {"checked_at": _now(), "results": results}
        target = _state_file(ws)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, indent=1))
        tmp.replace(target)
    return state(ws)


def check_in_background(ws) -> bool:
    """Start a check on a thread when sources exist and the last answer is old. Returns whether one was started."""
    if not list_sources(ws) or not state(ws)["stale"] or _lock.locked():
        return False
    threading.Thread(target=lambda: check(ws), name="velora-update-check", daemon=True).start()
    return True


# ---- fetching -------------------------------------------------------------------------------------------------------------
def pip_requirement(source: dict) -> str:
    spec = "git+" + authed_url(source) + "@" + source["ref"]
    return spec + (f"#subdirectory={source['subdirectory']}" if source.get("subdirectory") else "")


def fetch_wheels(ws, packages: list[str], log=lambda line: None, run=None) -> list[str]:
    """Build a wheel of each named app into the drop folder. Returns the wheel file names that appeared."""
    run = run or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=1800))
    by_name = {_norm(s["package"]): s for s in list_sources(ws)}
    folder = drop_dir(ws)
    before = {p.name for p in folder.glob("*.whl")}
    for package in packages:
        s = by_name.get(_norm(package))
        if not s:
            raise RuntimeError(f"{package} has no update source.")
        cmd = [sys.executable, "-m", "pip", "wheel", "--no-deps", "--disable-pip-version-check", "-w", str(folder), pip_requirement(s)]
        log("$ " + mask(" ".join(cmd), s))
        done = run(cmd)
        for line in mask((done.stdout or "") + (done.stderr or ""), s).strip().splitlines()[-12:]:
            log("  " + line)
        if done.returncode:
            raise RuntimeError(f"Could not build {package} from {s['url']} (exit {done.returncode}).")
    return sorted({p.name for p in folder.glob("*.whl")} - before)


if __name__ == "__main__":                                                    # python -m velora.upgrade.online <workspace>   (for a timer)
    from ..workspace import Workspace
    result = check(Workspace(Path(sys.argv[1])))
    for row in result["sources"]:
        print(f"{row['package']}: installed {row['installed'] or '-'}, online {row['latest'] or '?'}{'  UPDATE AVAILABLE' if row['available'] else ''}{'  ERROR ' + row['error'] if row['error'] else ''}")
