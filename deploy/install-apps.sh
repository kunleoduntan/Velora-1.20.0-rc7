#!/usr/bin/env bash
# Install Velora apps (velora_erp, velora_projectone, velora_governance, velora_admin, carematrix, energyone) into the server's venv.
#   sudo bash deploy/install-apps.sh --source git+https://github.com/YOUR-USER/velora.git@main velora_governance
#   sudo bash deploy/install-apps.sh --source /path/to/velora-checkout --root /srv/velora carematrix velora_erp
# Options: --root DIR (default /srv/velora)  --source SPEC (git+https URL[@ref] or a local checkout)  --dry-run
# Why a script: a hand-typed `pip install git+...#subdirectory=apps/<app>` breaks on a stray space (pip then reports
# "does not appear to be a Python project") or when the pip path is repeated as an argument ("Invalid requirement: '/srv/velora/venv/bin/pip'").
set -euo pipefail
ROOT=/srv/velora; SOURCE=""; DRY=0; APPS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT="${2:?--root needs a directory}"; shift 2;;
    --source) SOURCE="${2:?--source needs a value}"; shift 2;;
    --dry-run) DRY=1; shift;;
    -h|--help) sed -n 2,8p "$0"; exit 0;;
    -*) echo "Unknown option: $1" >&2; exit 2;;
    *) APPS+=("$1"); shift;;
  esac
done
[ -n "$SOURCE" ] || { echo "Give --source (a git+https URL or a local checkout)." >&2; exit 2; }
[ "${#APPS[@]}" -gt 0 ] || { echo "Name at least one app, e.g. velora_governance." >&2; exit 2; }
PIP="$ROOT/venv/bin/pip"
[ "$DRY" = 1 ] || [ -x "$PIP" ] || { echo "No pip at $PIP; check --root." >&2; exit 1; }
case "$SOURCE" in *[[:space:]]*) echo "The source must not contain spaces: '$SOURCE'" >&2; exit 2;; esac
SPECS=()
for app in "${APPS[@]}"; do
  case "$app" in *[!A-Za-z0-9_]*|"") echo "Invalid app name: '$app' (letters, digits and underscores only)" >&2; exit 2;; esac
  if [ -d "$SOURCE/apps/$app" ]; then SPECS+=("$SOURCE/apps/$app")
  elif [ -d "$SOURCE" ]; then echo "No such app in $SOURCE/apps: $app" >&2; exit 1
  else case "$SOURCE" in git+*) SPECS+=("$SOURCE#subdirectory=apps/$app");; *) echo "Source is neither a directory nor a git+ URL: $SOURCE" >&2; exit 2;; esac; fi
done
# --no-deps would skip the app's own libraries, so let pip resolve them; the framework is already installed.
if [ "$DRY" = 1 ]; then echo "+ runuser -u velora -- $PIP install --upgrade ${SPECS[*]}"; exit 0; fi
runuser -u velora -- "$PIP" install --upgrade "${SPECS[@]}"
echo
echo "Installed. Now register each app for a company and restart:"
for app in "${APPS[@]}"; do echo "  sudo -u velora VELORA_WORKSPACE=$ROOT/workspace $ROOT/venv/bin/velora install-app $app"; done
echo "  sudo systemctl restart velora"
