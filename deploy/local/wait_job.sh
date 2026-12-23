#!/usr/bin/env bash
# 等 atlas-system 里的一个 K8s 任务做完，边跑边把它的日志打出来；失败退出码 1。
#
#   deploy/local/wait_job.sh <任务名> [最多等几秒，默认 600]
#
# ★ 不用 kubectl wait：它只能等「完成」，任务失败了也要干等到超时。
set -euo pipefail
NS=atlas-system
job="$1" deadline=$((SECONDS + ${2:-600})) shown=false

state() {
  kubectl -n $NS get job "$job" \
    -o jsonpath='{range .status.conditions[?(@.status=="True")]}{.type}{"\n"}{end}'
}

while :; do
  now="$(state)"
  # 容器起来了就跟着看日志，直到它跑完；跟断了不要紧，下面照样按任务的状态判断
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
