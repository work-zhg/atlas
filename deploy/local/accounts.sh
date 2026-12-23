#!/usr/bin/env bash
# 跑一次账号任务（infra-platform/accounts），等它做完。镜像、清单、口令都用集群里那份（deploy/services/accounts.yaml）。
#
#   deploy/local/accounts.sh apply                照清单建库、建账号、授权（apply.sh 每次部署都跑）
#   deploy/local/accounts.sh check                只看不改：和清单不一样的地方
#   deploy/local/accounts.sh rotate report kms    换这几个服务的口令，不停服务；--all 是全部。最多要四十多分钟
#   deploy/local/accounts.sh seal                 收回公用账号：全部服务都换成自己的账号以后才能跑
#   deploy/local/accounts.sh seal --undo          放开：退回用公用账号的旧版本之前先跑它
set -euo pipefail
cd "$(dirname "$0")/../.."
[ $# -gt 0 ] || { sed -n '2,9s/^# \{0,1\}//p' "$0"; exit 1; }
NS=atlas-system
job="atlas-accounts-$1"

if [ "$(kubectl -n $NS get job "$job" --ignore-not-found -o jsonpath='{.status.active}')" = 1 ]; then
  echo "同样的任务还在跑：deploy/local/wait_job.sh $job 看它的进度" >&2
  exit 1
fi
kubectl -n $NS delete job "$job" --ignore-not-found --wait=true >/dev/null
kubectl -n $NS create job "$job" --from=cronjob/atlas-accounts --dry-run=client -o json \
  | python3 -c 'import json, sys
job = json.load(sys.stdin)
job["spec"]["template"]["spec"]["containers"][0]["args"] = sys.argv[1:]
# 不算在定时任务名下：算进去的话，跑完就可能被它按「只留最近两个」清掉，这边还没来得及看结果
job["metadata"].pop("ownerReferences", None)
json.dump(job, sys.stdout)' "$@" | kubectl apply -f - >/dev/null
deploy/local/wait_job.sh "$job" 3600
# 向量库开始（或不再）认口令：它只在启动时读，所以要重启，检索停几秒。本机的向量库不在集群里，不管它
vector_store() {  # vector_store <口令，空 = 不要口令>
  local now
  kubectl -n atlas-infra get statefulset/qdrant >/dev/null 2>&1 || return 0
  now="$(kubectl -n atlas-infra get secret qdrant --ignore-not-found -o jsonpath='{.data.api_key}' | base64 --decode)"
  [ "$now" != "$1" ] || return 0
  if [ -n "$1" ]; then
    kubectl -n atlas-infra create secret generic qdrant --from-literal=api_key="$1" --dry-run=client -o yaml \
      | kubectl apply -f - >/dev/null
  else
    kubectl -n atlas-infra delete secret qdrant >/dev/null
  fi
  kubectl -n atlas-infra rollout restart statefulset/qdrant
  kubectl -n atlas-infra rollout status statefulset/qdrant --timeout=300s
}
# 标签记下收没收回：deploy/server/deploy.sh 按它决定 Langfuse 用哪个口令连库
case "$*" in
  seal)
    vector_store "$(kubectl -n $NS get secret atlas-qdrant -o jsonpath='{.data.api_key}' | base64 --decode)"
    kubectl -n $NS label secret atlas-accounts sealed=true --overwrite >/dev/null ;;
  "seal --undo")
    vector_store ""
    kubectl -n $NS label secret atlas-accounts sealed- >/dev/null ;;
esac
