# D13 · 用户中心没有 C4 图，还有 12 张业务表没有画（已修）

> **已修**：用户中心补了整套 C4 图（上下文、容器、组件、6 张代码图、登录和授权两张时序图），Agent 服务补了记忆、鉴权两张代码图，缺的表都画进图里；run_file 从来没人写，删掉了

**严重程度**：中　**类型**：文档缺失

## 位置

- `README.md:21`
- `usercenter/README.md:5`
- `usercenter/services/usercenter/src/atlas_usercenter/db/models.py:1`

## 不一致的地方

README 说「每个系统一套 C4 图」，但 `c4-model/` 里没有用户中心。它是登录和权限的唯一数据源，有 22 张表。

其他没有出现在表结构里的表：
- Agent：`app_user`、`memory_backfill`、`memory_user_setting`、`message_feedback`、`run_file`、`sandbox_execution`、`skill_usage_daily`、`thread_memory`
- 模型平台：`gw_param_style`
- MCP 网关：`mcp_platform_service`、`mcp_platform_tool`
- TeamFlow：`tf_audit_event`

## 影响

权限出问题时影响所有系统，却没有图可查；它引用的设计文档目录也不在仓库里。

## 建议

先补用户中心的上下文图、容器图、组件图，以及登录、授权快照两张时序图。其他表在下次改到对应模块时补。
