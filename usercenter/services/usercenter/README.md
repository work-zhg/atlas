# atlas-usercenter

用户中心的后端：用户、组织、租户、应用目录与权限，统一登录。设计见 `c4-model/usercenter/`。

它不认识别的业务包：atlas 其它包不 import 它，它也不 import 它们（根 pyproject 的 import-linter 守着），只共用 `infra-platform/libs` 里的公共库。

## 命令

| 命令 | 说明 |
|---|---|
| `python -m atlas_usercenter serve` | 起 HTTP 服务（默认 :8030） |
| `python -m atlas_usercenter migrate` | 升级用户中心库，同步内置应用（用户中心自己的操作、菜单、内置角色） |
| `python -m atlas_usercenter bootstrap --company 星海科技 --account admin --name 管理员 --email …` | 第一次部署：建根部门和首个超级管理员，临时密码只输出这一次 |
| `python -m atlas_usercenter bootstrap-system --code platform --company 平台运营 --account admin --name … --email …` | 建系统租户（平台方自己的企业，只能有一个；运营中心只开给它） |
| `python -m atlas_usercenter jwt-keygen` | 生成一把访问令牌的签名私钥，放进部署 Secret |
| `python -m atlas_usercenter params \| config \| openapi` | 应用参数、启动配置、接口说明，见 `atlas_servicekit` |

## 接口

| 组 | 路径 | 给谁 | 怎么认调用方 |
|---|---|---|---|
| 登录 | `/api/v1/auth/…` | 浏览器、手机 App、API 网关（取公钥集） | 登录时验账号密码，之后认刷新令牌 |
| 管理 | `/api/v1/…` | 用户中心前端 | 网关写的 `X-Uid`、`X-Tenant-Id`；每个接口声明要的操作码 |
| 开放 | `/open/v1/…` | 其他应用的服务端 | 内网免令牌：`X-Caller-App` 是应用编码，只看得到自己应用的角色、数据编码；网关不转发 |
| 运营 | `/ops/v1/…` | 运营中心 | 每个请求带签名和时间戳；网关不转发 |

- 一页数据、一批人用 `/batch` 结尾的接口一次问完，不要循环调单条的。
- 租户停用或到期后，开放接口里的权限查询照常回答「无权限」，应用不用自己记租户状态。

## 代码

| 包 | 内容 |
|---|---|
| `kernel/` | 共享内核：租户作用域（漏设企业会报错）、审计 |
| `tenants/` | 企业的状态、到期、名额 |
| `directory/` | 部门树、负责人、人员、数字员工、密码；授权落到哪些人 |
| `catalog/` | 应用目录：操作码、菜单、数据编码、角色，给企业开通哪些应用；用户中心自己的目录在 `builtin.py`，升级库时同步 |
| `auth/` | 登录、令牌、会话、登录日志 |
| `authz/` | 角色授权、岗位、超级管理员保护；一个人的有效权限只在 `effective.py` 一处算 |
| `dataperm/` | 数据权限：单条和整类的授权、Owner 规则、有效级别 |
| `provisioning/` | 开通企业：建企业、首个管理员、补发临时密码、删企业 |
| `access/` | 每个请求是谁发的、在哪个企业、能不能做 |
| `assembly.py` | 把登录、授权接到人员与组织留的扩展点上 |
| `api/` | 四组接口 |

依赖只往一个方向，由根 pyproject 的 import-linter 契约「用户中心的领域分层」守着：
api → access、provisioning → assembly → auth、authz、dataperm → catalog、directory → tenants → kernel。

表与表之间建外键（引用 uuid）；除了 TeamFlow，别的服务都不建。

## 还没有实现

授权变更主动通知应用（Webhook；现在应用靠 30 秒缓存过期感知）、安全策略和审计日志的页面、接外部身份源（Keycloak）。

## 测试

```bash
uv run pytest usercenter/services/usercenter/tests        # 不连数据库，表放在内存里
```
