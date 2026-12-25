#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a; . ./.env; set +a
BASELINE="${BASELINE:-var/bench/baselines/agent-l1}"
[ -e "$BASELINE" ] || { echo "没有基线 $BASELINE"; exit 1; }
[ -n "${ATLAS_BENCH_UID:-}" ] || { echo "缺 ATLAS_BENCH_UID（用户中心里的评测用户 atlas-bench）"; exit 1; }
# shellcheck source=forward.sh
. deploy/local/forward.sh
out="$(mktemp)"
status=0
uv run python -m atlas_bench agent run agent-platform/bench/experiments/agent-baseline.yaml --gate | tee "$out" || status=$?
run_dir="$(sed -n 's/^运行目录：//p' "$out")"
rm -f "$out"
[ -n "$run_dir" ] || { echo "没拿到运行目录"; exit 1; }
uv run python -m atlas_bench agent compare "$BASELINE" "$run_dir" || status=$?
exit "$status"
