"""Node.js is needed once to compile the Desk. The installer and the repair script must get a new enough one even where the system's is ancient (Ubuntu 22.04 ships Node 12)."""
import hashlib
import io
import os
import platform
import re
import stat
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BLOCK = re.compile(r"# ---- BEGIN ensure_node.*?# ---- END ensure_node\n", re.S)
ARCH = {"x86_64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine())


def _block(script):
    m = BLOCK.search((ROOT / "deploy" / script).read_text())
    assert m, script
    return m.group(0)


def test_install_and_repair_use_the_same_bootstrap():
    assert _block("install.sh") == _block("repair-desk.sh")


@pytest.mark.parametrize("script", ["install.sh", "repair-desk.sh"])
def test_scripts_parse_and_no_longer_apt_install_an_ancient_node(script):
    assert subprocess.run(["bash", "-n", str(ROOT / "deploy" / script)]).returncode == 0
    text = (ROOT / "deploy" / script).read_text()
    assert "apt-get install -y nodejs npm" not in text and 'ensure_node "$ROOT/tools/node"' in text


def _tarball():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, body in (("node-v22.0.0-linux-x/bin/node", b"#!/bin/sh\necho v22.0.0\n"), ("node-v22.0.0-linux-x/bin/npm", b"#!/bin/sh\necho 10.0.0\n")):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(body), 0o755
            tf.addfile(info, io.BytesIO(body))
    return buf.getvalue()


def _run(tmp_path, *, system_node_major, corrupt=False):
    """Run ensure_node against a stub system node and a stub curl that serves a local fixture instead of the network."""
    bin_dir, serve, dest = tmp_path / "bin", tmp_path / "serve", tmp_path / "private-node"
    bin_dir.mkdir(); serve.mkdir()
    data = _tarball()
    fname = f"node-v22.0.0-linux-{ARCH}.tar.gz"
    digest = hashlib.sha256(b"something else" if corrupt else data).hexdigest()
    (serve / fname).write_bytes(data)
    (serve / "SHASUMS256.txt").write_text(f"{'0' * 64}  node-v22.0.0-darwin-arm64.tar.gz\n{digest}  {fname}\n")
    def script(name, body):
        p = bin_dir / name
        p.write_text("#!/bin/sh\n" + body)
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    # the system node answers `node -e '...version check...'` by exiting with its major compared to 18, as the real one would
    script("node", f'case "$1" in -e) [ {system_node_major} -ge 18 ]; exit $?;; *) echo v{system_node_major}.0.0;; esac\n')
    script("npm", "echo 6.0.0\n")
    script("curl", f'out=""; url=""; while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift 2;; -*) shift;; *) url="$1"; shift;; esac; done\n'
                   f'echo "$url" >> "{tmp_path}/curl.log"; cp "{serve}/$(basename "$url")" "$out"\n')
    code = f'{_block("install.sh")}\nensure_node "{dest}"; rc=$?; echo "rc=$rc"; echo "node=$(command -v node)"; exit $rc'
    env = {**os.environ, "PATH": f"{bin_dir}:/usr/bin:/bin"}
    r = subprocess.run(["bash", "-c", code], env=env, capture_output=True, text=True)
    return r, dest, tmp_path / "curl.log"


@pytest.mark.skipif(ARCH is None, reason="no Node.js build for this CPU")
def test_a_new_enough_system_node_is_used_and_nothing_is_downloaded(tmp_path):
    r, dest, log = _run(tmp_path, system_node_major=20)
    assert "rc=0" in r.stdout and not log.exists() and not dest.exists()


@pytest.mark.skipif(ARCH is None, reason="no Node.js build for this CPU")
def test_an_ancient_node_is_replaced_by_a_verified_private_one(tmp_path):
    r, dest, log = _run(tmp_path, system_node_major=12)
    assert "rc=0" in r.stdout, r.stderr
    assert f"node={dest}/bin/node" in r.stdout                                    # the private Node.js now comes first on PATH
    assert (dest / "bin" / "npm").exists()
    assert "nodejs.org/dist/latest-v22.x/SHASUMS256.txt" in log.read_text()


@pytest.mark.skipif(ARCH is None, reason="no Node.js build for this CPU")
def test_a_download_that_fails_its_checksum_is_refused(tmp_path):
    r, dest, _ = _run(tmp_path, system_node_major=12, corrupt=True)
    assert "rc=1" in r.stdout and "failed its checksum" in r.stderr and not (dest / "bin" / "node").exists()
