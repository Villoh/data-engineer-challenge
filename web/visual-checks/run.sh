#!/usr/bin/env sh
# Visual checks of the dashboard in a headless Chromium, with playwright-cli (optional host tool, not a
# dependency of web/). Usage: visual-checks/run.sh <check> [base-url] [out-dir]
#   checks: shots range responsive axe-browser contrast-compute keyboard modes aria strips perf refresh-trace
#   base-url: a running dashboard, default http://localhost:5173/ (npm run dev, proxies /api to :5000)
#   strips, perf and refresh-trace are meant for the production build: npm run build && npx vite preview
set -eu
here=$(cd "$(dirname "$0")" && pwd)
check=$1
base=${2:-http://localhost:5173/}
out=${3:-$here/../.visual-checks}
mkdir -p "$out"
script=$(sed "s#__BASE__#$base#g; s#__OUT__#$out#g; s#__AXE__#$here/../node_modules/axe-core/axe.min.js#g" "$here/$check.js")
playwright-cli -s=visual-checks open about:blank >/dev/null 2>&1 || true
playwright-cli -s=visual-checks run-code "$script"
