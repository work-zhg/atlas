#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

FILES="$PWD/deploy/local/observability"
image() { sed -n "s#^ *image: \(docker.io/prom/$1:.*\)\$#\1#p" deploy/local/70-observability.yaml; }
run() { docker run --rm --network none -v "$FILES:/files:ro" -v "$work:/work:ro" -w /files --entrypoint "$1" "${@:2}"; }
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
chmod 755 "$work"

run promtool "$(image prometheus)" test rules base-rules.test.yaml

uv run --quiet python scripts/board_promql.py > "$work/board.test.yaml"
chmod 644 "$work/board.test.yaml"
run promtool "$(image prometheus)" test rules /work/board.test.yaml

sed -e "s#__OPS_PAYLOAD__#{msg_type: text, content: {text: '{{ template \"ops.text.zh-CN\" . }}'}}#" \
    -e 's#^templates: .*#templates: [/files/message.tmpl]#' "$FILES/alertmanager.yaml" > "$work/alertmanager.yaml"
run amtool "$(image alertmanager)" check-config /work/alertmanager.yaml

for status in firing resolved; do
  cat > "$work/$status.json" <<JSON
{"receiver": "ops", "status": "$status", "commonLabels": {"alertname": "服务不可用", "severity": "critical"},
 "commonAnnotations": {"title_en": "Service unavailable"},
 "alerts": [{"status": "$status", "annotations": {"summary": "带\"引号\"的说明", "summary_en": "Has \"quotes\""},
             "startsAt": "2026-01-01T00:00:00Z", "endsAt": "2026-01-01T00:06:35Z"}]}
JSON
done
chmod 644 "$work"/*
expect() {
  local text
  text="$(run amtool "$(image alertmanager)" template render --template.glob=/files/message.tmpl \
    --template.data="/work/$1.json" --template.text="{{ template \"ops.text.$2\" . }}")"
  [ "$text" = "$3" ] || { printf '消息和预期不一样（%s，%s）：\n%s\n' "$1" "$2" "$text" >&2; exit 1; }
}
expect firing zh-CN $'【平台告警·严重】服务不可用\n带"引号"的说明（从 01-01 08:00 起）'
expect resolved zh-CN $'【平台告警·已恢复】服务不可用\n带"引号"的说明（08:00 起，共 6m35s）'
expect firing en-US $'[Platform alert · Critical] Service unavailable\nHas "quotes" (since 01-01 08:00)'
expect resolved en-US $'[Platform alert · Resolved] Service unavailable\nHas "quotes" (since 08:00, lasted 6m35s)'
echo "✓ 基础告警、看板的 PromQL、消息模板、Alertmanager 配置都对"
