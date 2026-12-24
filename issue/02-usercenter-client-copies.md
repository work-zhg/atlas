# 02 · 用户中心客户端有 9 份实现，错误处理已经不一致（已修）

> **已修**：抽成共享库 atlas_ucclient（infra-platform/libs/ucclient，C4 见 c4-model/infra-platform/code-ucclient.html），11 处都换成它；失败只在库里归类一次，「没有开通」的说明统一。

**级别**：P1

## 位置

- `agent-platform/services/agent/src/atlas_agent/auth/uc.py:58`
- `agent-platform/services/knowledge/src/atlas_knowledge/access/usercenter.py:155`
- `agent-platform/services/mcpgateway/src/atlas_mcpgateway/access/usercenter.py:249`
- `agent-platform/services/memory/src/atlas_memory/perms.py:67`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/perms.py:134`
- `agent-platform/services/skill/src/atlas_skill/access/usercenter.py:81`
- `coderepo/services/coderepo/src/atlas_coderepo/access/usercenter.py:59`
- `report/services/report/src/atlas_report/access/usercenter.py:59`
- `teamflow/services/teamflow/src/atlas_teamflow/usercenter.py:49`

## 现状

每个服务各写一份 HTTP 调用、错误码映射、分批和授权快照缓存。已经出现的差异：

| 情况 | 处理 |
|---|---|
| 企业没开通本应用（403 `APP_NOT_ENABLED`） | 只有 MCP 网关明确提示「没有开通」；Agent 服务和 TeamFlow 透传 403；知识库、模型平台、技能、代码仓库、报表按「用户中心 / 权限校验暂不可用」报 503 |
| 取授权快照返回 422 | 报表当作未登录；代码仓库报「暂时无法校验权限」 |
| 超时 | 技能 5 秒，另有多份是 10 秒 |

提交 `695d10c` 修过「没开通 MCP 网关时一直重试」，9 份客户端里只改了 MCP 网关这一份。

## 影响

- 企业没开通某个应用时，用户看到「稍后重试」，而重试永远不会成功；运维也会误判为用户中心故障。
- 用户中心新增错误码或改协议，要改 9 处。

## 建议

在 `infra-platform/libs/` 新建共享客户端库（该目录已有 `kmsclient`、`opsapi` 等先例），收进：请求与身份头透传、错误码到异常类型的映射、分批、快照缓存。各服务只留自己的数据编码和领域映射。

可以先单独修 `APP_NOT_ENABLED`，再逐个服务迁移。

**成本**：中。逐个服务迁移，回归各服务的登录校验、数据权限和未开通场景。
