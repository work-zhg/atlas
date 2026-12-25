#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a; . ./.env; set +a
if [ -z "${ATLAS_BENCH_UID:-}" ]; then
  echo "没有 ATLAS_BENCH_UID，跳过冒烟"
  exit 0
fi
# shellcheck source=forward.sh
. deploy/local/forward.sh
uv run python -m atlas_bench agent run agent-platform/bench/experiments/agent-l0.yaml --gate
