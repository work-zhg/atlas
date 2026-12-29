#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

if [ -f .env ]; then
  given="$(export -p)"
  # shellcheck disable=SC1091
  set -a; . ./.env; set +a
  eval "$given"
fi
NS=atlas-observability
FILES=deploy/local/observability
sum() { openssl dgst -sha256 -r | cut -c1-16; }

token="$(kubectl -n atlas-system get secret atlas-monitoring -o jsonpath='{.data.alert_token}' | base64 --decode)"
[ -n "$token" ] || { echo "Secret atlas-monitoring 里没有 alert_token：先跑 deploy/local/secrets.sh" >&2; exit 1; }

bot="${ATLAS_OPS_BOT_URL:-}"
locale="${ATLAS_OPS_LOCALE:-zh-CN}"
grep -q "define \"ops.text.${locale}\"" "$FILES/message.tmpl" || { echo "ATLAS_OPS_LOCALE 只能是 zh-CN 或 en-US" >&2; exit 1; }
case "$bot" in
  "") echo "★ 没配 ATLAS_OPS_BOT_URL：告警不会发到群里，只在「监控告警」页面上看得到" ;;
  https://open.feishu.cn/* | https://open.larksuite.com/*)
    payload="{msg_type: text, content: {text: '{{ template \"ops.text.${locale}\" . }}'}}" ;;
  https://oapi.dingtalk.com/* | https://qyapi.weixin.qq.com/*)
    payload="{msgtype: text, text: {content: '{{ template \"ops.text.${locale}\" . }}'}}" ;;
  *) echo "ATLAS_OPS_BOT_URL 不是飞书、钉钉、企业微信的机器人地址" >&2; exit 1 ;;
esac
alertmanager() {
  if [ -n "$bot" ]; then
    awk -v payload="$payload" '{ i = index($0, "__OPS_PAYLOAD__"); if (i) $0 = substr($0, 1, i - 1) payload; print }' \
      "$FILES/alertmanager.yaml"
  else
    sed '/^  - name: ops$/q' "$FILES/alertmanager.yaml"
  fi
}

config_map() { kubectl -n "$1" create configmap "$2" --from-file="$3" --dry-run=client -o yaml | kubectl apply -f -; }
config_map $NS atlas-prometheus "$FILES/prometheus.yaml"
config_map $NS atlas-base-rules "$FILES/base-rules.yaml"
config_map $NS-node atlas-log-collector "$FILES/log-collector.yaml"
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
