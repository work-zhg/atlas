#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

MODE="${1:-render}"
if [ -f .env ]; then set -a; . ./.env; set +a; fi
export GATEWAY_INTERNAL_INGRESS="${GATEWAY_INTERNAL_INGRESS:-$(awk '$1 == "clusterIP:" {print $2}' deploy/server/traefik-values.yaml):80}"

CONF=/etc/openresty/atlas
STATE=/var/lib/atlas-gateway
LOGS=/var/log/atlas-gateway
ACME=/var/www/acme
ADMIN="http://127.0.0.1:8081"
IMAGE="${GATEWAY_IMAGE:-openresty/openresty:1.27.1.2-bookworm-fat}"
UNIT=atlas-gateway
MOUNTS=(-v /etc/openresty:/etc/openresty:ro -v /etc/letsencrypt:/etc/letsencrypt:ro -v "$ACME:$ACME:ro"
        -v "$STATE:$STATE" -v "$LOGS:$LOGS")

need_root() { [ "$(id -u)" = 0 ] || { echo "要以 root 运行"; exit 1; }; }

nginx_test() {
  docker run --rm --network host "${MOUNTS[@]}" "$IMAGE" nginx -t -q -c "$CONF/nginx.conf"
}

render_to() {
  local out="$1"; shift
  rm -rf "$out"
  uv run --package atlas-gateway python -m atlas_gateway --out "$out" --install-dir "$CONF" "$@"
}

wait_up() {
  local _
  for _ in $(seq 20); do
    curl -s -o /dev/null "$ADMIN/readyz" && return 0
    sleep 1
  done
  echo "网关没起来：80 / 443 是不是还被占着？journalctl -u $UNIT -n 50 看原因" >&2
  journalctl -u "$UNIT" -n 20 --no-pager >&2 || true
  return 1
}

apply() {
  local new="${CONF}.new" prev="${CONF}.prev"
  render_to "$new" "$@"
  rm -rf "$prev"
  [ -d "$CONF" ] && mv "$CONF" "$prev"
  mv "$new" "$CONF"
  if ! nginx_test; then
    echo "nginx -t 不通过，换回旧配置" >&2
    rm -rf "$CONF"
    [ -d "$prev" ] && mv "$prev" "$CONF"
    exit 1
  fi
  if systemctl is-active --quiet "$UNIT"; then
    systemctl reload "$UNIT"
    echo "已 reload：旧 worker 做完手上的请求再退出（长连接最多 30 秒）"
  else
    systemctl enable --now "$UNIT"
    wait_up
    echo "已启动"
  fi
}

install() {
  need_root
  export DEBIAN_FRONTEND=noninteractive
  rm -f /etc/apt/sources.list.d/openresty.list /usr/share/keyrings/openresty.gpg
  apt-get update -q
  apt-get install -y -q curl ca-certificates certbot logrotate
  command -v docker >/dev/null || { echo "缺 docker（cluster-setup.sh 装的）"; exit 1; }
  docker pull -q "$IMAGE"

  mkdir -p "$STATE" "$LOGS" "$ACME" /etc/openresty
  chown nobody:nogroup "$STATE"

  local mounts; mounts="$(printf '%s ' "${MOUNTS[@]}")"
  cat >"/etc/systemd/system/$UNIT.service" <<UNITEOF
# 由 deploy/server/gateway.sh 写入：API 网关（OpenResty 容器，host 网络，占 80 / 443 和本机 8081）
[Unit]
Description=Atlas API gateway (OpenResty)
Requires=docker.service
After=docker.service network-online.target
Wants=network-online.target

[Service]
ExecStartPre=-/usr/bin/docker rm -f $UNIT
ExecStart=/usr/bin/docker run --rm --name $UNIT --network host --ulimit nofile=65536:65536 --stop-signal SIGQUIT $mounts $IMAGE nginx -c $CONF/nginx.conf -g 'daemon off;'
ExecReload=/usr/bin/docker kill -s HUP $UNIT
ExecStop=/usr/bin/docker stop -t 35 $UNIT
Restart=always
RestartSec=2
TimeoutStopSec=45

[Install]
WantedBy=multi-user.target
UNITEOF
  systemctl daemon-reload

  mkdir -p /etc/letsencrypt/renewal-hooks/deploy
  cat >/etc/letsencrypt/renewal-hooks/deploy/atlas-gateway <<HOOKEOF
#!/bin/sh
exec $(pwd)/deploy/server/gateway.sh reload
HOOKEOF
  chmod +x /etc/letsencrypt/renewal-hooks/deploy/atlas-gateway
  systemctl enable --now certbot.timer 2>/dev/null || true

  cat >/etc/logrotate.d/atlas-gateway <<ROTEOF
$LOGS/*.log {
  daily
  rotate 14
  missingok
  notifempty
  compress
  delaycompress
  sharedscripts
  postrotate
    docker kill -s USR1 $UNIT >/dev/null 2>&1 || true
  endscript
}
ROTEOF
  echo "装好了。下一步：deploy/server/gateway.sh cert（申请证书），之后 deploy/server/gateway.sh"
}

cert() {
  need_root
  apply --allow-missing-certs
  local extra=()
  [ "${CERTBOT_STAGING:-}" = 1 ] && extra+=(--staging)
  if [ -n "${CERTBOT_EMAIL:-}" ]; then extra+=(-m "$CERTBOT_EMAIL"); else extra+=(--register-unsafely-without-email); fi
  local host
  for host in $(uv run --package atlas-gateway python -m atlas_gateway --hosts); do
    if [ -f "/etc/letsencrypt/live/$host/fullchain.pem" ]; then
      echo "$host 已有证书"
      continue
    fi
    certbot certonly --webroot -w "$ACME" -d "$host" --non-interactive --agree-tos "${extra[@]}"
  done
  apply
}

case "$MODE" in
  install) install ;;
  render) need_root; apply ;;
  cert) cert ;;
  reload) need_root; nginx_test && systemctl reload "$UNIT" ;;
  status)
    curl -s "$ADMIN/readyz"; echo
    curl -s "$ADMIN/bans"; echo
    ;;
  unban)
    : "${2:?用法：deploy/server/gateway.sh unban <IP>}"
    curl -s -X DELETE "$ADMIN/bans/$2"; echo
    ;;
  *) echo "用法：deploy/server/gateway.sh [install|render|cert|reload|status|unban IP]"; exit 1 ;;
esac
