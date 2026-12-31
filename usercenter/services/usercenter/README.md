# 用户中心（usercenter）

用户中心的后端：用户、组织、租户、应用目录与权限，统一登录。设计见 `c4-model/usercenter/`。

它不认识别的业务包：atlas 其它包不 import 它，它也不 import 它们（根 pyproject 的 import-linter 守着），只共用 `infra-platform/libs` 里的公共库。

## 在本机跑

```bash
make up                # PostgreSQL
make uc-migrate
make uc-bootstrap COMPANY=星海科技 ACCOUNT=admin NAME=管理员 EMAIL=admin@example.com   # 只有第一次；临时密码只显示这一次
make uc-dev            # 后端 http://localhost:8030 和前端一起起
```

没配签名私钥时每次启动临时生成一把：重启以后要重新登录，本机够用。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/usercenter.yaml`，照 `config/usercenter.example.yaml` 写；集群里 `deploy/local/config/usercenter.yaml` |
| 系统参数（登录有效期、密码规则、输错几次锁定） | 本机 `python -m atlas_usercenter params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/usercenter.json` |
| 机密 | 数据库账号、签发登录令牌的私钥：`deploy/services/usercenter.yaml` 的 `secrets` |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 所有系统一起 401 | 签名私钥和 API 网关拿到的公钥对不上：`/uc/api/v1/auth/jwks` 有没有正在用的那把 |
| 所有系统一起 502、503，提示用户中心不可用 | 本服务的 Pod；它不可用时别的系统判不了权限，会一起报错 |
| 某个人登录不了 | 人员详情的「登录记录」：密码错、被锁定、账号停用；企业停用或到期时全企业都登录不了 |
| 刚授了权不生效 | 各系统缓存 30 秒 |
| 新用户一直没有 Git 账号 | 先看运营中心里这家企业的「代码仓库」是不是停用了。再看表 `uc_git_account`：没有这个人的行，看系统参数 `coderepo.url` 填了没有；有行但 `status` 是空的，原因在 `error`，到 `retry_at` 会自动重试 |
| 某个系统说「编码不存在」 | 它的操作码、数据编码没录全，照那个服务 README 的「用户中心登记」补 |

## 接口

| 组 | 路径 | 给谁 | 怎么认调用方 |
|---|---|---|---|
| 登录 | `/api/v1/auth/…` | 浏览器、手机 App、API 网关（取公钥集） | 登录时验账号密码，之后认刷新令牌 |
| 管理 | `/api/v1/…` | 用户中心前端 | 网关写的 `X-Uid`、`X-Tenant-Id`；每个接口声明要的操作码 |
| 开放 | `/open/v1/…` | 其他应用的服务端 | 内网免令牌：`X-Caller-App` 是应用编码，只看得到自己应用的角色、数据编码；网关不转发 |
| 运营 | `/ops/v1/…` | 运营中心 | 每个请求带签名和时间戳；网关不转发 |

- 一页数据、一批人用 `/batch` 结尾的接口一次问完，不要循环调单条的。
- 租户停用或到期后，开放接口里的权限查询照常回答「无权限」，应用不用自己记租户状态。

## 企业能用哪些应用

默认都能用，表 `uc_tenant_app` 是黑名单：某家企业的某个应用 `status` 是 `disabled`，这家才不能用。没有行、`active` 的都是能用。
所以接入一个新应用以后，所有企业马上能用，不用给每家补数据。在运营中心「企业 → 应用」里停用、恢复。

- 平台在应用目录里停用了一个应用，所有企业都用不了，企业的页面上也不再出现它。
- 只给平台自己用的应用（运营中心、KMS）登记成「仅系统租户」，别的企业用不了，也看不到。
- 应用大家都能用、但有几个角色只给平台的（监控告警、报表平台），在角色上勾「只给平台企业」：别的企业在角色列表里看不到，
  也分配不了；平台企业换了一家，旧的那家马上失去这个角色。
- 应用登记了「企业管理员角色」的，能用它的每家企业的首个管理员自动得到这个角色。

## 一类数据给几个应用用

数据编码归登记它的那个应用：只有它能登记数据、改 Owner。别的应用也要按它判断权限时，在应用目录的数据编码里把它们填进
「允许来查权限的应用」，它们只能查，改不了。现在只有数据视图 `DataView` 用到：数据平台登记，监控告警和报表平台来查。

## Git 账号

Git 账号跟着代码仓库走：企业能用代码仓库，它的每个人和数字员工就有平台 Gitea 上的账号和访问令牌，系统租户也一样。
运营中心里停用了这家企业的代码仓库，账号跟着停用，恢复后账号也恢复。

- 新增用户一提交，就马上调代码仓库服务开通；停用、重新启用也一样。不管从哪个入口建的都算，建用户不用等 Gitea。
- 没成的由后台补：每 5 秒拿用户表和开通记录（`uc_git_account`）对比一次，15 秒后重试，之后越隔越久，最长 10 分钟。以前就有的用户也这样补上。

系统参数 `coderepo.url` 空着就不启用。平台的 Gitea 怎么配，见
[代码仓库的 README](../../../coderepo/services/coderepo/README.md#平台提供的-gitea)。

## 代码

| 包 | 内容 |
|---|---|
| `kernel/` | 共享内核：租户作用域（漏设企业会报错）、审计 |
| `tenants/` | 企业的状态、到期、名额 |
| `directory/` | 部门树、负责人、人员、数字员工、密码；授权落到哪些人 |
| `catalog/` | 应用目录：操作码、菜单、数据编码、角色，企业能不能用一个应用；用户中心自己的目录在 `builtin.py`，升级库时同步 |
| `auth/` | 登录、令牌、会话、登录日志 |
| `authz/` | 角色授权、岗位、超级管理员保护；一个人的有效权限只在 `effective.py` 一处算 |
| `dataperm/` | 数据权限：单条和整类的授权、Owner 规则、有效级别 |
| `gitaccounts/` | 用户的 Git 账号：新增、停用、启用后马上调代码仓库服务，没成的由后台补 |
| `provisioning/` | 开通企业：建企业、首个管理员、补发临时密码、删企业 |
| `access/` | 每个请求是谁发的、在哪个企业、能不能做 |
| `assembly.py` | 把登录、授权接到人员与组织留的扩展点上 |
| `api/` | 四组接口 |

依赖只往一个方向，由根 pyproject 的 import-linter 契约「用户中心的领域分层」守着：
api → access、gitaccounts、provisioning → assembly → auth、authz、dataperm → catalog、directory → tenants → kernel。

表与表之间建外键（引用 uuid）；除了 TeamFlow，别的服务都不建。

## 还没有实现

授权变更主动通知应用（Webhook；现在应用靠 30 秒缓存过期感知）、安全策略和审计日志的页面、接外部身份源（Keycloak）。

## 运维命令

| 命令 | 说明 |
|---|---|
| `python -m atlas_usercenter serve` | 起 HTTP 服务（默认 :8030） |
| `python -m atlas_usercenter migrate` | 升级用户中心库，同步内置应用（用户中心自己的操作、菜单、内置角色） |
| `python -m atlas_usercenter bootstrap --company 星海科技 --account admin --name 管理员 --email …` | 第一次部署：建根部门和首个超级管理员，临时密码只输出这一次 |
| `python -m atlas_usercenter bootstrap-system --code platform --company 平台运营 --account admin --name … --email …` | 建系统租户（平台方自己的企业，只能有一个；运营中心只开给它） |
| `python -m atlas_usercenter move-system --to default` | 把系统租户换成已有的企业：标记、「仅系统租户」的应用一起搬，原来的变成普通企业。人和授权不搬，换完由新企业的管理员在用户中心里重新授；可以重跑 |
| `python -m atlas_usercenter jwt-keygen` | 生成一把访问令牌的签名私钥，放进部署 Secret |
| `python -m atlas_usercenter params \| config \| openapi` | 应用参数、启动配置、接口说明，见 `atlas_servicekit` |

## 测试

```bash
uv run pytest usercenter/services/usercenter/tests        # 不连数据库，表放在内存里
```
