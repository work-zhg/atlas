# 代码仓库（coderepo）

把公司几台代码托管服务（自建 GitLab、Gitea、GitHub 组织）上的「谁有账号、账号是谁的、他有哪些 SSH 公钥、
在哪些项目上是什么角色」放在一处管，以实例为准。人和数字员工都以用户中心的 uid 为主体。
设计、原理、C4 图见 `c4-model/coderepo/design-coderepo.html`；界面原型 `agent-platform/doc/prototype/coderepo.html`。

库里只存实例给不了的两样：接入了哪些实例（令牌是 KMS 密文）、实例账号是平台上的谁。项目、成员角色、公钥
每次从实例现取，改动直接写到实例；不同步、不缓存，也没有定时任务。只管公钥，不碰私钥。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_coderepo`（五个领域：access / instances / accounts / keys / grants，入口 api/） | `coderepo/services/coderepo/` |
| 管理界面 coderepo-ui（Next.js，basePath `/coderepo-ui`） | `coderepo/web/` |
| 部署 | `deploy/services/coderepo.yaml`、页面在 `deploy/images.yaml` 的 `sites`；网关 `infra-platform/gateway/routes.yaml` |

## 在本机跑

```bash
make up                                    # PostgreSQL
uv run python -m atlas_coderepo migrate
uv run python -m atlas_coderepo serve      # http://localhost:8120
```

接入实例要 KMS 和用户中心在跑，还要一台能连上的 GitLab、Gitea 或 GitHub 组织。
实例跑在本机的，先把 `127.0.0.1/32` 加进系统参数 `host.allowed_networks`：默认不许连本机。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/coderepo.yaml`，照 `config/coderepo.example.yaml` 写；集群里 `deploy/local/config/coderepo.yaml` |
| 系统参数（KMS、用户中心的地址，调实例的超时） | 本机 `python -m atlas_coderepo params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/coderepo.json` |
| 机密 | 数据库账号、运营接口的签名密钥：`deploy/services/coderepo.yaml` 的 `secrets`。实例的令牌在页面里填，交 KMS 加密存库 |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| `INSTANCE_UNREACHABLE` | 从 Pod 里能不能连上那台实例；证书有没有过期 |
| `ADDRESS_BLOCKED` | 实例的地址落在平台自己的网段里。确实要接入的，把它的地址（写到 /32）加进系统参数 `host.allowed_networks`，再重启服务 |
| `INSTANCE_UNAUTHORIZED` | 令牌过期或被吊销，在实例的设置里换一个；要的权限见「接入实例要的令牌」 |
| `INSTANCE_RATE_LIMITED` | 实例限流了，过一会儿再试 |
| 页面慢 | 每次都从实例现取，实例慢它就慢：看指标 `http_client_duration_seconds` |
| 少了人或项目 | 以实例上的为准。GitLab 上看令牌的持有人是不是管理员 |

## 接口

**管理接口**（经 API 网关 `/coderepo/v1/…`，网关写 `X-Uid`、`X-Tenant-Id`）：实例、项目成员、成员账号、公钥、
邮箱候选、对不上的账号、离职处理，见 `api/admin.py` 顶部。

**内部接口**（只在集群内，网关不登记）：`http://atlas-coderepo.atlas-system.svc.cluster.local:8120`，
请求头 `X-Caller-App: atlas`（只收它）、`X-Uid` 写操作人、`X-Tenant-Id`。

| 接口 | 请求 | 返回 |
|---|---|---|
| `GET /internal/v1/instances` | | `[{instance_id, name, kind, base_url, ssh_endpoint, can_create, can_manage_keys, healthy}]` |
| `GET /internal/v1/subjects/{uid}/accounts` | | `[{account_uuid, instance_id, instance_name, username, state, created_by_platform, external}]` |
| `POST /internal/v1/subjects/{uid}/accounts` | `{instance_id, username?}` | 同上一条（201） |
| `POST /internal/v1/subjects/{uid}/keys` | `{instance_id, public_key, title?}` | `{remote_key_id, title, fingerprint}`（201，同指纹幂等） |
| `DELETE /internal/v1/subjects/{uid}/keys/{remote_key_id}?instance_id=` | | 204（实例上没了也算成功） |

能否替主体操作：本人、数字员工的所有者（本服务向用户中心核对 owner）、对这个实例读写，三者满足其一。
建账号只给数字员工的所有者或实例读写的人（人的账号找代码仓库管理员）。公钥 id 由 Agent 平台自己存。

失败统一 `{code, message, details}`：403 `INTERNAL_ONLY`、`SUBJECT_FORBIDDEN`、`SELF_CREATE_FORBIDDEN`、
`INSTANCE_LEVEL_FORBIDDEN`；409 `NOT_SUPPORTED`（这类实例做不到，message 里写原因）、`NO_ACCOUNT`、
`ACCOUNT_EXISTS`、`KEY_TAKEN`（`details.holder`）、`INSTANCE_NOT_WRITABLE`；422 `PRIVATE_KEY_REJECTED`、
`INVALID_PUBLIC_KEY`；503 `INSTANCE_UNAUTHORIZED`（令牌失效）、`INSTANCE_UNREACHABLE`、`UC_UNAVAILABLE`、
`KMS_UNAVAILABLE`。

**运营接口**（`/ops/v1`，运营中心签名）：租户创建（什么都不用准备）、删除（分批删本租户的账号对应和实例，
实例上的东西一样不动）。

## 用户中心登记

代码里只用到下面的编码，不往用户中心写应用目录。由运营人员在运营中心「系统 → 应用管理」里录入，编码必须一致。

**应用**

| 编码 | 名称 | 入口地址 | 说明 |
|---|---|---|---|
| `coderepo` | 代码仓库 | `/coderepo-ui/` | 开给需要管代码仓库的租户；应用范围内的人都能进（项目维护者不需要额外授权） |

**数据编码**

| 编码 | 名称 | 说明 |
|---|---|---|
| `CodeRepoInstance` | 代码仓库实例 | 按单个实例（数据 id = 实例 uuid）或「全部」授，取高的：只读看成员、账号、项目；读写管账号、公钥和所有项目的成员；Owner 还能换令牌、改设置、断开。接入新实例要「全部」读写 |

没有操作码。项目维护者能不能管某个项目的成员，按他在实例上的有效角色判（GitLab 维护者、GitHub/Gitea 管理员），
不在用户中心授。

★ 接入实例时，本服务把它登记成「代码仓库实例」的一条数据、接入的人是 Owner（用户中心规定数据的第一条授权
必须有 Owner），之后才能按单个实例授权；断开时删掉这条数据。

## 运营中心、KMS 登记

- 运营中心：系统 `coderepo`，能力 `lifecycle`，模块数据编码 `OpsCodeRepo`（`deploy/local/params/opscenter.json`）；
  运营密钥是 Secret `atlas-ops-keys` 的 `coderepo`（`secrets.sh` 建）。
- KMS：密钥 `coderepo.instance-credential`，调用方 `coderepo`（加密、解密、换新），写在 `deploy/local/kms-keys.json`。

## 接入实例要的令牌

| 类型 | 凭据 | 要求 |
|---|---|---|
| GitLab（只接自建） | 管理员的个人访问令牌 | 持有人是管理员；scope 要 `api` 和 `sudo`（sudo 用来按某个人的身份筛出他能管的项目） |
| GitHub 组织 | 组织安装的 GitHub App：App id、安装号、App 私钥（PEM） | 安装在这个组织上；权限：Organization · Members 读写（邀请）、Repository · Administration 读写（协作者）、Metadata 只读 |
| Gitea | 管理员令牌 | 持有人是管理员 |

能力差别（界面上做不到的置灰并说明）：GitHub 不能建账号（只能邀请）、不能代管个人公钥、不能停用账号（只能移出
组织）、不能按人筛项目；Gitea 没有权限到期。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-coderepo -- …`）

```bash
python -m atlas_coderepo migrate   # Pod 的 initContainer 也会跑
```

## 测试

```bash
uv run pytest -q coderepo/services/coderepo/tests   # 数据库是内存里的假的；假用户中心、假 GitLab、LocalKms
```
