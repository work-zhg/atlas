# 16 · 数据库列类型和 UUIDv7 在各服务重复实现

**级别**：P3

## 位置

- `agent-platform/services/mcpgateway/src/atlas_mcpgateway/db/types.py:1`
- `coderepo/services/coderepo/src/atlas_coderepo/db/types.py:1`
- `usercenter/services/usercenter/src/atlas_usercenter/ids.py:1`
- `infra-platform/libs/appconfig/src/atlas_appconfig/db.py:12`

## 现状

`db/types.py` 有 12 份，`uuid7()` 有 10 份。注释说明这是「服务之间不共享代码包」的约定。

## 影响

代码小而稳定，目前没有问题。但 `infra-platform/libs` 已经是跨服务共享库，这条约定的理由变弱了。修一个时间或 UUID 的问题要改十多处。

## 建议

新建叶子库 `atlas_dbtypes`，新服务直接用，老服务顺手迁移。或者明确记录为有意取舍。

**成本**：小。每个服务改 import，不涉及数据。

## 处理（2026-12-23，已修）

编号、当前时间收到 `atlas_base`，列类型和连接池收到 `atlas_servicekit`，各服务自己的那份已删；`scripts/check_conventions.py` 会查有没有再写一份。
