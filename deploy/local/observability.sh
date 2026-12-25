#!/usr/bin/env bash
# 部署指标库、告警、日志库、采集器（70-observability.yaml，配置在 observability/）。apply.sh 在 ATLAS_ALERTING=on 时调，
# 在监控告警平台、日志查询之前；也可以单独跑，重复跑只更新变了的。
#
# 要改的（环境变量或 .env）：
#   ATLAS_OPS_BOT_URL           运维群机器人的地址（飞书、钉钉、企业微信）。没配就不发，只在「监控告警」页面上看得到
#   ATLAS_LOGS_MIN_FREE_DISK    整个磁盘只剩这么多时日志库停收，默认 14GB
set -euo pipefail
cd "$(dirname "$0")/../.."

if [ -f .env ]; then
  # .env 里的不盖掉调用方给的
  given="$(export -p)"
  # shellcheck disable=SC1091
  set -a; . ./.env; set +a
  eval "$given"
fi
NS=atlas-observability
FILES=deploy/local/observability
sum() { openssl dgst -sha256 -r | cut -c1-16; }

# 告警转给监控告警平台时带的令牌：secrets.sh 建在 atlas-system，这里抄一份
token="$(kubectl -n atlas-system get secret atlas-monitoring -o jsonpath='{.data.alert_token}' | base64 --decode)"
[ -n "$token" ] || { echo "Secret atlas-monitoring 里没有 alert_token：先跑 deploy/local/secrets.sh" >&2; exit 1; }

bot="${ATLAS_OPS_BOT_URL:-}"
case "$bot" in
  "") echo "★ 没配 ATLAS_OPS_BOT_URL：告警不会发到群里，只在「监控告警」页面上看得到" ;;
  https://open.feishu.cn/* | https://open.larksuite.com/*)
    payload="{msg_type: text, content: {text: '{{ template \"ops.text\" . }}'}}" ;;
  https://oapi.dingtalk.com/* | https://qyapi.weixin.qq.com/*)
    payload="{msgtype: text, text: {content: '{{ template \"ops.text\" . }}'}}" ;;
  *) echo "ATLAS_OPS_BOT_URL 不是飞书、钉钉、企业微信的机器人地址" >&2; exit 1 ;;
esac
alertmanager() {
  if [ -n "$bot" ]; then
    awk -v payload="$payload" '{ i = index($0, "__OPS_PAYLOAD__"); if (i) $0 = substr($0, 1, i - 1) payload; print }' \
      "$FILES/alertmanager.yaml"
  else  # 没有机器人：ops 这一路还在，只是不发
    sed '/^  - name: ops$/q' "$FILES/alertmanager.yaml"
  fi
}

config_map() { kubectl -n "$1" create configmap "$2" --from-file="$3" --dry-run=client -o yaml | kubectl apply -f -; }
config_map $NS atlas-prometheus "$FILES/prometheus.yaml"
config_map $NS atlas-base-rules "$FILES/base-rules.yaml"
config_map $NS-node atlas-log-collector "$FILES/log-collector.yaml"
# ★ 机器人地址、令牌从标准输入给，不出现在命令行里（同一台机器上谁都看得到别人的命令行）
umask 077; work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
alertmanager > "$work/alertmanager.yaml"
cp "$FILES/message.tmpl" "$work/"
printf %s "$token" > "$work/alert_token"
printf %s "$bot" > "$work/ops_bot_url"
kubectl -n $NS create secret generic atlas-alertmanager --from-file="$work" --dry-run=client -o yaml | kubectl apply -f -

class="$(kubectl get storageclass -o name | sed -n 's#.*/\(local-path-retain\)$#\1#p')"
[ -n "$class" ] || class="$(kubectl get storageclass \
  -o jsonpath='{range .items[?(@.metadata.annotations.storageclass\.kubernetes\.io/is-default-class=="true")]}{.metadata.name}{"\n"}{end}' | head -1)"
[ -n "$class" ] || { echo "集群里没有默认的 StorageClass" >&2; exit 1; }
sed -e "s#__STORAGE_CLASS__#${class}#" \
    -e "s#__LOGS_MIN_FREE_DISK__#${ATLAS_LOGS_MIN_FREE_DISK:-14GB}#" \
    -e "s#__ALERTMANAGER_SUM__#$(cat "$work"/* | sum)#" \
    -e "s#__COLLECTOR_SUM__#$(sum < "$FILES/log-collector.yaml")#" deploy/local/70-observability.yaml | kubectl apply -f -
for each in deploy/atlas-prometheus deploy/atlas-alertmanager deploy/atlas-victorialogs deploy/atlas-kube-state-metrics; do
  kubectl -n $NS rollout status "$each" --timeout=300s
done
for each in ds/atlas-node-exporter ds/atlas-log-collector; do
  kubectl -n $NS-node rollout status "$each" --timeout=300s
done
