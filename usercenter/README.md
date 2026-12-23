# 用户中心（atlas-usercenter）

用户、组织与权限的唯一数据源，也是统一登录的地方：用户中心签访问 JWT、发公钥集（`/api/v1/auth/jwks`），API 网关本地验签，把 `X-Uid`、`X-Tenant-Id` 写进请求头。接入的内部系统（AI TeamFlow、Atlas 等）在**服务端**调用开放接口 `/open/v1` 获取用户、部门与本应用的授权 —— 内网免令牌，应用身份 = 请求头 `X-Caller-App`（应用编码），租户 = `X-Tenant-Id`（缺省按 `X-Uid` 推）。见 doc/identity-propagation-design.html。SSO 以后用 Keycloak，只换登录背后的校验。

设计文档：`prototype/usercenter/docs/`（总体设计 `system-design.html` 与四个模块的详细设计）。

## 运行

```bash
make up                       # PG / Redis 等（会建 atlas_usercenter 库）
make uc-migrate               # 迁移 + 同步内置应用（用户中心自身的操作 / 菜单 / 内置角色）
make uc-bootstrap COMPANY=星海科技 ACCOUNT=admin NAME=管理员 EMAIL=admin@example.com
                              # 首次部署：根部门 + 首个超级管理员（临时密码只输出这一次）
make uc-web-install           # 前端依赖
make uc-dev                   # 后端 :8030 + 前端 :3100（/api 由 Next 反向代理到后端）
```

测试：`uv run pytest usercenter/services/usercenter/tests`（不连数据库：`infra-platform/testing/mock_pg.py` 顶替 asyncpg，表放在内存里）。

## 结构

```
usercenter/
  src/atlas_usercenter/
    db/            表模型（自增 id + uuid 逻辑主键，外键引用 uuid）
    migrations/    alembic
    kernel/        共享内核：租户作用域、审计、按企业清除数据
    tenants/       租户：企业的状态、到期、名额
    directory/     人员与组织：部门树、负责人、人、数字员工、凭据；授权落到谁（SubjectResolver）
    catalog/       应用目录：应用、操作、菜单、数据编码、角色、给企业开通；内置应用在每次 migrate 时同步
    auth/          登录与会话：登录、刷新、登出、访问令牌、登录日志
    authz/         角色授权：有效权限计算、授权、岗位、超级管理员保护
    dataperm/      数据权限：单条数据和整类数据的授权、Owner 规则、有效级别
    provisioning/  租户开通：建企业、补发临时密码、删企业
    access/        调用身份：每个请求是谁发的、在哪个企业、能不能做
    assembly.py    装配：把登录、授权接到人员与组织定义的扩展点上
    api/           登录、管理（/api/v1）、开放（/open/v1）、运营（/ops/v1）接口
  tests/           按模块的 HTTP 级测试
  web/             管理台前端（Next.js + antd）
```

依赖只往一个方向，由根 pyproject 的 import-linter 契约「用户中心的领域分层」保证：api → access、provisioning → assembly → auth、authz、dataperm → catalog、directory → tenants → kernel。设计图见 `c4-model/usercenter/`。

边界：`atlas_usercenter` 不 import atlas 的任何包，atlas 的任何包也不 import 它（根 pyproject 的 import-linter 契约）。

## 与设计文档的偏差（首版）

| 项 | 设计 | 实现 | 原因 |
| --- | --- | --- | --- |
| 会话 | Redis | PG（`uc_session`，只存 SHA-256） | 少一个依赖；规模足够 |
| 有效权限缓存 | 按「用户 + 授权版本号」缓存 | 不缓存，每次按索引计算 | 数万用户规模查询足够快；计算入口只有 `authz/effective.py`，需要时再加 |
| 选人 / 选部门 | — | 新增 `/api/v1/directory/users`、`/directory/depts`，登录即可用 | 数据授权的 Owner（普通用户）也要能选人、选组织 |
| 外键 | — | 建外键（引用 uuid） | 本仓运行时库的约定是不建外键；用户中心按其详细设计建外键，库独立，不影响运行时 |

未实现（P1 及以后）：Webhook 变更通知、Secret 平滑轮换、元数据上报、operator 之外的应用内分享界面、安全策略与审计日志的页面、Keycloak。
