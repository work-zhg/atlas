# 沙箱的 egress sidecar：上游镜像加 commands_only.py。凭据代理只解开绑定了凭据的网站，浏览器的连接一律原样转发
# （c4-model/agent/credentials/design-credentials.html 原理 5）。升级上游镜像时，下面的 RUN 会检查它用到的函数还在不在。
#
#   proxy     命令行智能体的会话 Pod 用：要访问集群里的模型网关，不拦集群网段
#   baseline  原生沙箱用：多一份平台底线 deny.always
#
# ★ deny.always 优先级高于逐沙箱的出站策略，sidecar 每分钟热加载；路径是上游写死的
#   （components/egress/pkg/policy/always_rules.go）。sidecar 由 lifecycle server 注入，挂不进 ConfigMap，
#   只能打进镜像。
# ★ deny.always 按目标集群生成（deploy/local/egress-rules.sh），不进仓库：集群网段因集群而异。
#   集群网段变了就重新生成、重建镜像、滚动重启 opensandbox-sbx。
FROM sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/egress:release-1.1.1 AS proxy
COPY commands_only.py /var/egress/mitmscripts/commands_only.py
ENV OPENSANDBOX_EGRESS_MITMPROXY_SCRIPT=/var/egress/mitmscripts/commands_only.py
RUN cd /var/egress/mitmscripts && PYTHONDONTWRITEBYTECODE=1 python3 -c \
    "import commands_only as c; c.system._load_active_vault_shared, c.system._host_matches, c.system.ActiveVaultLookupError"

FROM proxy AS baseline
COPY deny.always /var/egress/rules/deny.always
