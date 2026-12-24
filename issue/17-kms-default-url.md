# 17 · 同一个 KMS 地址参数，各服务的默认值不同（已修）

> **已修**：代码仓库、报表、数据平台里写成集群域名的默认值（KMS、报表平台、分析库）都改成本机地址，集群地址放 `deploy/local/params/`（新增 dataplatform.json）；配置检查会拦住再写进去的。

**级别**：P3

## 位置

- `coderepo/services/coderepo/src/atlas_coderepo/settings.py:93`
- `report/services/report/src/atlas_report/settings.py:101`
- `agent-platform/services/agent/src/atlas_agent/config.py:211`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/settings.py:110`
- `agent-platform/services/mcpgateway/src/atlas_mcpgateway/settings.py:120`

## 现状

代码仓库、报表默认指向集群内域名 `atlas-kms.atlas-system.svc.cluster.local:8110`；其他服务默认 `127.0.0.1:8110`。

## 影响

在宿主机单独启动代码仓库或报表时连不上 KMS，和其他服务表现不同。把部署命名空间写进代码，换环境时也容易漏配。

## 建议

统一为本机默认值，集群地址由部署配置给出。改之前先确认这两个服务的线上配置已显式设置 `kms.url`，否则会断连。

**成本**：小。先核对线上配置。
