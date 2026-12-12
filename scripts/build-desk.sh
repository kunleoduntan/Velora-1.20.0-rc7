#!/bin/sh
# Source preparation. Full production qualification remains scripts/release_gate.sh.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
rm -f "$ROOT/desk-build-manifest.json"
cd "$ROOT/frontend"
command -v node >/dev/null && command -v npm >/dev/null || { echo 'Node.js and npm are required.' >&2; exit 1; }
node -e 'if (+process.versions.node.split(".")[0] < 18) { console.error("Node.js 18+ required; use a supported Node.js LTS (22 recommended)"); process.exit(1) }'
if [ "${VELORA_NPM_OFFLINE:-0}" = 1 ]; then
    npm ci --offline --include=dev --no-audit --no-fund
else
    npm ci --include=dev --no-audit --no-fund --fetch-retries=2 --fetch-timeout=60000
fi
(cd "$ROOT" && NODE_PATH="$ROOT/frontend/node_modules" node scripts/compile-doctype-scripts.cjs)
npm run build
cd "$ROOT"
"${PYTHON:-python3}" scripts/verify_visual_desk.py frontend/dist
"${PYTHON:-python3}" scripts/publish_qualified_desk.py
"${PYTHON:-python3}" scripts/verify_visual_desk.py velora/desk
if [ "${VELORA_ASSET_BASE:-/}" = / ]; then
    "${PYTHON:-python3}" scripts/desk_build_manifest.py record
else
    echo "Custom asset base: prebuilt installer manifest not produced."
fi
echo 'Desk bundled into velora/desk'
