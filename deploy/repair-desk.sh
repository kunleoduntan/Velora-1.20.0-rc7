#!/usr/bin/env bash
# Repair existing rc6 or rc7 Desk without touching databases, installed Python code or app registrations.
set -euo pipefail
ROOT=/srv/velora
DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT="${2:?}"; shift 2;;
    --dry-run) DRY=1; shift;;
    *) echo "Usage: sudo bash deploy/repair-desk.sh [--root /srv/velora] [--dry-run]" >&2; exit 2;;
  esac
done
# ---- BEGIN ensure_node (identical in install.sh and repair-desk.sh: a test keeps them in step)
# Node.js 18+ and npm are needed once, to compile the Desk. The system's are used when they are new enough (Ubuntu 22.04 and 20.04 ship Node 12 and 10, which cannot build it);
# otherwise the official Node.js 22 LTS build for this CPU is downloaded into DEST with its published SHA-256 verified, and put first on PATH. The system's Node.js is never changed.
ensure_node() {
  dest="$1"
  if command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1 && node -e 'process.exit(+process.versions.node.split(".")[0] >= 18 ? 0 : 1)' >/dev/null 2>&1; then return 0; fi
  [ "$(uname -s)" = Linux ] || { echo "Error: install Node.js 18+ (22 LTS recommended) yourself and rerun; no private Node.js is available for $(uname -s)." >&2; return 1; }
  case "$(uname -m)" in
    x86_64) arch="x64";;
    aarch64|arm64) arch="arm64";;
    *) echo "Error: no Node.js build for $(uname -m). Install Node.js 18+ (22 LTS recommended) and rerun." >&2; return 1;;
  esac
  base="https://nodejs.org/dist/latest-v22.x"
  tmp="$(mktemp -d)"
  curl -fsSL -o "$tmp/SHASUMS256.txt" "$base/SHASUMS256.txt" || { echo "Error: could not download the Node.js checksum list from nodejs.org (is the network blocked?). Install Node.js 18+ yourself and rerun." >&2; rm -rf "$tmp"; return 1; }
  file="$(awk -v suffix="-linux-$arch.tar.gz" 'length($2) > length(suffix) && substr($2, length($2) - length(suffix) + 1) == suffix { print $2; exit }' "$tmp/SHASUMS256.txt")"
  [ -n "$file" ] || { echo "Error: nodejs.org lists no Linux $arch build." >&2; rm -rf "$tmp"; return 1; }
  curl -fsSL -o "$tmp/$file" "$base/$file" || { echo "Error: could not download $file from nodejs.org." >&2; rm -rf "$tmp"; return 1; }
  ( cd "$tmp" && grep -F " $file" SHASUMS256.txt | sha256sum -c --status - ) || { echo "Error: the Node.js download failed its checksum; not using it." >&2; rm -rf "$tmp"; return 1; }
  mkdir -p "$dest" && tar -xzf "$tmp/$file" -C "$dest" --strip-components=1 --no-same-owner && rm -rf "$tmp"
  [ -x "$dest/bin/node" ] && [ -x "$dest/bin/npm" ] || { echo "Error: the Node.js archive did not unpack as expected." >&2; return 1; }
  if id velora >/dev/null 2>&1; then chown -R velora:velora "$dest"; fi
  PATH="$dest/bin:$PATH"; export PATH
}
# ---- END ensure_node

SOURCE="$(cd "$(dirname "$0")/.." && pwd)"
PY="$ROOT/venv/bin/python"
if [ "$DRY" = 1 ]; then
  printf '%s\n' 'Check matching installed framework and active Desk; install missing Node.js/npm; build locked frontend as velora; verify assets; stop service; back up and publish Desk; restart or roll back.'
  exit 0
fi
[ "$(id -u)" = 0 ] || { echo 'Run using sudo.' >&2; exit 1; }
[ -x "$PY" ] && [ -d "$ROOT/workspace" ] || { echo 'Existing Velora installation required.' >&2; exit 1; }
# Import installed code, never the checkout in the current directory.
DESK="$(runuser -u velora -- "$PY" -I - "$ROOT/workspace" <<'PY'
import sys
from pathlib import Path
import velora
from velora.workspace import Workspace, resolve_desk_path
if velora.__version__ not in ('1.20.0rc6', '1.20.0rc7'):
    raise SystemExit('Repair requires the matching installed framework 1.20.0rc6 or 1.20.0rc7; no files changed.')
ws = Workspace(sys.argv[1])
desk = Path(velora.__file__).resolve().parent / 'desk'
active = resolve_desk_path(ws)
if active and Path(active).resolve() != desk:
    raise SystemExit('Custom Desk path configured; resolve the override before repair: ' + active)
if not desk.is_dir() or desk.is_symlink() or not (desk/'manifest.json').is_file():
    raise SystemExit('Expected installed package Desk directory not found')
print(desk)
PY
)"
systemctl is-active --quiet velora || { echo 'Velora service must be running before repair.' >&2; exit 1; }
ensure_node "$ROOT/tools/node" || exit 1
node -e 'if (+process.versions.node.split(".")[0] < 18) { console.error("Install supported Node.js LTS (22 recommended) and rerun."); process.exit(1) }'
WORK="$(mktemp -d /tmp/velora-desk-repair.XXXXXXXX)"
trap 'rm -rf -- "$WORK"' EXIT
# Work in a private copy, not in the caller's checkout or home directory.
cp -a "$SOURCE/frontend" "$SOURCE/scripts" "$SOURCE/apps" "$SOURCE/velora_notify" "$SOURCE/velora_search" "$SOURCE/velora" "$WORK/"
rm -rf "$WORK/frontend/node_modules" "$WORK/frontend/dist"
chown -R velora:velora "$WORK"
runuser -u velora -- env PATH="$PATH" HOME="$ROOT" PYTHON="$PY" VELORA_NPM_OFFLINE="${VELORA_NPM_OFFLINE:-0}" bash "$WORK/scripts/build-desk.sh"
# Preserve current files in a separate directory. Do not stop the service until the build succeeds.
BACKUP="$(runuser -u velora -- mktemp -d "$ROOT/desk-backup.XXXXXXXX")"
runuser -u velora -- cp -a "$DESK" "$BACKUP/desk"
systemctl stop velora
if runuser -u velora -- "$PY" -I - "$WORK" "$DESK" <<'PY'
import sys
from pathlib import Path
work, desk = map(Path, sys.argv[1:])
sys.path.insert(0, str(work/'scripts'))
from publish_qualified_desk import publish
from verify_visual_desk import verify
verify(work/'frontend/dist')
publish(work/'frontend/dist', desk)
verify(desk)
PY
then
  if systemctl start velora && sleep 3 && systemctl is-active --quiet velora; then
    echo "Visualisation Desk installed. Previous Desk retained at $BACKUP/desk. Hard-refresh your browser."
    exit 0
  fi
fi
echo 'Desk publication or service restart failed; restoring previous Desk.' >&2
systemctl stop velora || true
runuser -u velora -- "$PY" -I - "$WORK" "$BACKUP/desk" "$DESK" <<'PY'
import sys
from pathlib import Path
work, backup, desk = map(Path, sys.argv[1:])
sys.path.insert(0, str(work/'scripts'))
from publish_qualified_desk import publish
publish(backup, desk)
PY
systemctl start velora
exit 1
