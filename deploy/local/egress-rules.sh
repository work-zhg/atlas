#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

out=docker/egress/deny.always
cidrs="${SANDBOX_DENY_CIDRS:-}"
if [ -z "$cidrs" ]; then
  pods="$(kubectl get ippools.crd.projectcalico.org -o jsonpath='{range .items[*]}{.spec.cidr}{"\n"}{end}' \
    2>/dev/null || true)"
  [ -n "$pods" ] || pods="$(kubectl get nodes -o jsonpath='{range .items[*]}{.spec.podCIDRs[*]}{"\n"}{end}' \
    | tr ' ' '\n')"
  svcs="$(kubectl get servicecidrs -o jsonpath='{range .items[*]}{.spec.cidrs[*]}{"\n"}{end}' 2>/dev/null \
    | tr ' ' '\n' || true)"
  if [ -z "$svcs" ]; then
    svcs="$(kubectl create service clusterip atlas-cidr-probe --tcp=80:80 --clusterip=1.1.1.1 \
      --dry-run=server -o name 2>&1 | sed -n 's/.*valid IPs is \([0-9a-f.:/,]*\).*/\1/p' | tr ',' '\n' || true)"
  fi
  [ -n "$pods" ] || { echo "取不到 Pod 网段，用 SANDBOX_DENY_CIDRS 指定" >&2; exit 1; }
  [ -n "$svcs" ] || { echo "取不到 Service 网段，用 SANDBOX_DENY_CIDRS 指定" >&2; exit 1; }
  cidrs="$(printf '%s\n%s\n' "$pods" "$svcs" | sed '/^$/d' | sort -u)"
fi

{
  echo "# 由 deploy/local/egress-rules.sh 生成：集群 $(kubectl config current-context 2>/dev/null || echo '?')，$(date +%F)"
  echo "# 集群的 Pod / Service 网段"
  printf '%s\n' $cidrs
  echo "# 链路本地（云上的元数据服务 169.254.169.254）"
  echo "169.254.0.0/16"
} >"$out"
echo "已写 ${out}：" >&2
cat "$out" >&2
