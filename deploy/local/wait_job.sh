#!/usr/bin/env bash
set -euo pipefail
NS=atlas-system
job="$1" deadline=$((SECONDS + ${2:-600})) shown=false

state() {
  kubectl -n $NS get job "$job" \
    -o jsonpath='{range .status.conditions[?(@.status=="True")]}{.type}{"\n"}{end}'
}

while :; do
  now="$(state)"
  if ! $shown && [ -n "$(kubectl -n $NS get pods -l job-name="$job" \
       -o jsonpath='{.items[*].status.containerStatuses[*].state.running}{.items[*].status.containerStatuses[*].state.terminated}')" ]; then
    shown=true
    kubectl -n $NS logs -f "job/$job" --tail=-1 || true
    continue
  fi
  case "$now" in
    *Complete*) exit 0 ;;
    *Failed*) echo "✗ 任务 ${job} 失败" >&2; exit 1 ;;
  esac
  if [ "$SECONDS" -gt "$deadline" ]; then
    echo "任务 ${job} 还没做完，不等了：kubectl -n $NS describe job $job" >&2
    kubectl -n $NS get pods -l job-name="$job" >&2 || true
    exit 1
  fi
  sleep 2
done
