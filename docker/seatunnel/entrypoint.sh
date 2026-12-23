#!/bin/sh
# 参数原样交给 SeaTunnel 的客户端：--config /etc/atlas-sync/job.json -m local
set -eu
H=/opt/seatunnel
exec java \
  "-Xms256m" "-Xmx${SYNC_HEAP_MB}m" -XX:+ExitOnOutOfMemoryError \
  "-Duser.timezone=${TZ}" "-Djava.io.tmpdir=/tmp" "-DSEATUNNEL_HOME=$H" \
  "-Dseatunnel.config=$H/config/seatunnel.yaml" \
  "-Dhazelcast.config=$H/config/hazelcast.yaml" \
  "-Dhazelcast.client.config=$H/config/hazelcast-client.yaml" \
  "-Dlog4j2.configurationFile=$H/config/log4j2.properties" \
  "-Dhazelcast.logging.type=log4j2" "-Dhazelcast.phone.home.enabled=false" \
  -cp "$H/starter/seatunnel-starter.jar:$H/lib/*" \
  org.apache.seatunnel.core.starter.seatunnel.SeaTunnelClient "$@"
