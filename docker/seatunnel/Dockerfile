# 数据平台的同步镜像：SeaTunnel 只留用得到的几个包（c4-model/dataplatform/code-execution.html）。
#
#   docker build -f docker/seatunnel/Dockerfile -t atlas-seatunnel:2.3.13 docker/seatunnel
#
# ★ 为什么不用官方镜像：它带全部连接器，3 GB 多；这里只读 PostgreSQL、写 StarRocks，两个连接器就够，
#   整个镜像不到 400 MB。包都从 Maven Central 取，按 SHA-256 校验。
# ★ 一次同步一个 Pod，跑完就退：本地模式（-m local），引擎就在这个进程里，不组集群、不开端口。
#   配置由平台生成，挂在 /etc/atlas-sync/job.json（里面有两边的账号，来自一次性 Secret）。
# ★ 加一种业务库（MySQL……）：lib/ 里加它的 JDBC 驱动。
FROM eclipse-temurin:11-jre

ARG SEATUNNEL=2.3.13
ARG MAVEN=https://repo1.maven.org/maven2
WORKDIR /opt/seatunnel

ADD --chmod=644 --checksum=sha256:d67680057f02b8ffbf80557d92a8efc49a24fc0d4222f842d4217eac1aa48048 \
    ${MAVEN}/org/apache/seatunnel/seatunnel-starter/${SEATUNNEL}/seatunnel-starter-${SEATUNNEL}.jar starter/seatunnel-starter.jar
ADD --chmod=644 --checksum=sha256:d6be827cc6a529791f985a114fa65f032dde229b2c4b4f0b6ad1ae9328770d2e \
    ${MAVEN}/org/apache/seatunnel/connector-jdbc/${SEATUNNEL}/connector-jdbc-${SEATUNNEL}.jar connectors/
ADD --chmod=644 --checksum=sha256:48d5fa171da63fec8b43c72c75280b1ba17e16bf3a8d0354cfbeea23396094d2 \
    ${MAVEN}/org/apache/seatunnel/connector-starrocks/${SEATUNNEL}/connector-starrocks-${SEATUNNEL}.jar connectors/
ADD --chmod=644 --checksum=sha256:2a32a9dcbc42d67a50ad3a0de5efd102c8d2be46720045f2cbd6689f160ab7c7 \
    ${MAVEN}/org/postgresql/postgresql/42.7.8/postgresql-42.7.8.jar lib/
# StarRocks 的写入端用 MySQL 协议看一眼目标表在不在
ADD --chmod=644 --checksum=sha256:d77962877d010777cff997015da90ee689f0f4bb76848340e1488f2b83332af5 \
    ${MAVEN}/com/mysql/mysql-connector-j/8.4.0/mysql-connector-j-8.4.0.jar lib/

COPY --chmod=644 plugin-mapping.properties connectors/
COPY --chmod=644 config/*.yaml config/*.properties config/
COPY --chmod=755 entrypoint.sh /entrypoint.sh

RUN chmod 755 starter connectors lib config \
 && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin seatunnel
ENV SEATUNNEL_HOME=/opt/seatunnel TZ=UTC SYNC_HEAP_MB=1024
USER 10001
ENTRYPOINT ["/entrypoint.sh"]
