# 代码仓库（coderepo）

把公司几台代码托管服务（自建 GitLab、Gitea、GitHub 组织）上的「谁有账号、账号是谁的、他有哪些 SSH 公钥、
在哪些项目上是什么角色」放在一处管，以实例为准。人和数字员工都以用户中心的 uid 为主体。
设计、原理、C4 图见 `c4-model/coderepo/design-coderepo.html`；界面原型 `agent-platform/doc/prototype/coderepo.html`。

库里只存实例给不了的三样：接入了哪些实例（令牌是 KMS 密文）、实例账号是平台上的谁、哪个仓库由别的哪个系统在管。项目、成员角色、公钥
每次从实例现取，改动直接写到实例；不同步、不缓存，也没有定时任务。只管公钥，不碰私钥。

平台还给每家企业准备了一台自己的 Git 服务（Gitea，一家企业一个组织）。用户中心新建人或数字员工以后，本服务在上面
建好账号、分配一份访问令牌，令牌用 KMS 加密，存在账号对应那一行上；智能体在沙箱里用 Git 时，Agent 平台按身份来取。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_coderepo`（七个领域：access / instances / accounts / keys / grants / platform / repos，入口 api/） | `coderepo/services/coderepo/` |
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
| 机密 | 数据库账号、运营接口的签名密钥、推送通知的签名密钥、平台 Gitea 的管理员令牌：`deploy/services/coderepo.yaml` 的 `secrets`。企业接入的实例，令牌在页面里填，交 KMS 加密存库 |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| `INSTANCE_UNREACHABLE` | 从 Pod 里能不能连上那台实例；证书有没有过期 |
| `ADDRESS_BLOCKED` | 实例的地址落在平台自己的网段里。确实要接入的，把它的地址（写到 /32）加进系统参数 `host.allowed_networks`，再重启服务 |
| `INSTANCE_UNAUTHORIZED` | 令牌过期或被吊销，在实例的设置里换一个；要的权限见「接入实例要的令牌」 |
| `INSTANCE_RATE_LIMITED` | 实例限流了，过一会儿再试 |
| 新用户一直没有 Git 账号 | 用户中心的表 `uc_git_account`：`error` 是上一次失败的原因，`retry_at` 是下一次重试的时间。整家企业都没有的，看运营中心里这家企业的「代码仓库」是不是停用了，再看下面「平台提供的 Gitea」配了没有 |
| `ORG_TAKEN` | 平台 Gitea 上和企业编码同名的组织不是本服务建的，加数字后缀的也都被占用了。看那几个组织是谁的 |
| `NO_ROOM` | 这家企业在平台 Gitea 上的仓库加起来超过了系统参数 `repo.total_max_gb` |
| 推送以后别的系统过几分钟才更新 | 通知没到：看 Gitea 上那个仓库的 Webhook 最近一次的结果，要连得上 `push.callback_url`；再看本服务日志里「推送通知没有转到」 |
| `NOT_SUPPORTED`，说没有打开大文件存储 | 那台 Gitea 的 `LFS_START_SERVER` 是关的 |
| `REPO_TOO_LARGE`、`COMMIT_TOO_LARGE` | 仓库的文件数、一次提交的大小超过了系统参数 `repo.max_files`、`repo.commit_max_bytes` |
| 智能体拉代码要密码 | 先看这个人（或数字员工）有没有开通；用户自己给这台 Gitea 配了令牌时用他自己的那份 |
| 页面慢 | 每次都从实例现取，实例慢它就慢：看指标 `http_client_duration_seconds` |
| 少了人或项目 | 以实例上的为准。GitLab 上看令牌的持有人是不是管理员 |

## 平台提供的 Gitea

没配就不开通：接口回 409 `PLATFORM_GIT_OFF`，用户中心过 10 分钟再问，别的功能不受影响。要开通：

1. `deploy/server/gitea.sh` 起 Gitea。没有 Secret `atlas-coderepo-gitea` 时，它会生成一份管理员令牌放进去。
   Gitea 只往放行过的地址发推送通知，所以要先部署好本服务；以后重建了它的 Service，也要再跑一次。
2. 运营中心「系统 → 系统参数」，把代码仓库的 `platform_gitea.url` 填成 Gitea 的 HTTPS 地址。沙箱出口只给 443 端口的
   HTTPS 请求加令牌，填 `http://` 或别的端口，智能体用不了。
3. KMS 里要有密钥 `coderepo.account-token`（见「运营中心、KMS 登记」）。
4. `kubectl -n atlas-system rollout restart deploy/atlas-coderepo`。

之后用户中心把已有的用户都送过来开通，新增的用户当场送来，不用手工补。企业默认都能用代码仓库；
不想给某家开账号，就在运营中心停用它的代码仓库：

| 用户中心里 | Gitea 上 |
|---|---|
| 企业的第一个用户 | 登记平台 Git 服务，建组织（用企业编码；被别人占用了就加数字后缀）和团队 `everyone` |
| 新建人、数字员工 | 建账号「组织名-登录名」（随机密码，不能自己建仓库和组织），加入 `everyone`，分配令牌 `atlas-agent`（只能读写仓库） |
| 停用 | 停用账号，它的令牌和 SSH 公钥一起失效 |
| 重新启用 | 恢复账号，原来的令牌接着用 |
| 企业停用了代码仓库（运营中心「企业 → 应用」） | 全企业的账号一起停用，恢复后账号也恢复 |

- 平台 Gitea 不出现在管理页面的实例列表里，也不能在那里改。
- 账号、权限这些数据在平台的 PostgreSQL（库 `gitea`），Git 仓库文件在数据卷 `gitea-data`。平台的数据库备份不含仓库文件，
  两处一起备份用 `deploy/server/gitea.sh backup <目录>`。
- 换管理员令牌：删掉 Secret `atlas-coderepo-gitea`，重跑 `gitea.sh`，再重启本服务。
- 关闭或删除企业时，Gitea 上的组织、仓库和账号都不动。

## 接口

**管理接口**（经 API 网关 `/coderepo/v1/…`，网关写 `X-Uid`、`X-Tenant-Id`）：实例、项目成员、成员账号、公钥、
邮箱候选、对不上的账号、离职处理，见 `api/admin.py` 顶部。

**内部接口**（只在集群内，网关不登记）：`http://atlas-coderepo.atlas-system.svc.cluster.local:8080`，
请求头 `X-Caller-App`、`X-Tenant-Id`；写操作还要 `X-Uid`（操作人）。前两个 Git 账号的接口不看操作人。

| 接口 | 只收 | 请求 | 返回 |
|---|---|---|---|
| `POST /internal/v1/git-accounts/sync` | `usercenter` | `{tenant_code, tenant_name, subjects: [{uid, account, name, active}]}`，一次最多 50 人 | `[{uid, outcome: ready / suspended / failed, reason}]` |
| `GET /internal/v1/subjects/{uid}/git-tokens` | `atlas` | | `[{instance_id, base_url, path_prefix, username, token}]`，还没开通、已停用时是空的 |

`git-accounts/sync` 可以重复调：已经建好的不会重复建，一个人失败不影响同一批的其他人。

**仓库文件**（`/internal/v1/repos/…`）：别的系统把内容存在 Git 仓库里时用，现在是 Wiki。只收系统参数
`internal.repo_callers` 里的调用方；调用方用自己的编号（`key`）登记一个仓库，之后只能碰自己登记过的。

| 接口 | 做什么 |
|---|---|
| `POST /repos` | 在平台的 Gitea 上新建私有仓库，默认分支不许改写历史。同一个 `key` 再调一次返回同一个 |
| `GET /repos/choices`、`/repos/plan`，`POST /repos/adopt` | 使用企业自己接入的仓库：列出这个人是 Owner 的，看一眼有哪些成员、默认分支能不能推送，再登记。不改仓库里的任何东西。只支持 Gitea，GitLab、GitHub 会在 `notices` 里说明 |
| `GET`、`DELETE /repos/{key}` | 路径和拉取地址；不再管（只删登记，仓库不动） |
| `POST /repos/heads` | 一次问最多 100 个仓库的最新提交，一个连不上不影响别的 |
| `GET /repos/{key}/tree`、`/file`、`/commits`、`/changes` | 目录、一个文件的原文（字节流）、历史（一页 50 条）、两次提交之间变了什么 |
| `POST /repos/{key}/commits` | 提交一组改动，全部成功或全部不做；看到的不是最新的回 409 `FILE_STALE`；同一个 `request_id` 不会提交两次 |
| `PUT /repos/{key}/large-files/{sha256}?size=` | 存一个大文件（Git LFS），请求体就是内容，边收边转。只是存下来，还要提交指向它的指针文件；提交里有指针时改用 Gitea 的补丁接口，普通的提交接口会把指针再包一层 |
| `GET`、`PUT /repos/{key}/members`，`PUT /repos/{key}/everyone` | 读成员（`inherited=true` 带上从上级群组来的）、按名单设级别（`NONE` 是移除）；给不给「全体成员」只读，只有平台的 Gitea 有这个团队 |
| `PUT /repos/{key}/accounts/{uid}` | 企业自己接入的仓库，这个人第一次要拉取时建账号；没建成在 `reason` 里说明 |
| `GET /repos/{key}/push-rule`，`DELETE /repos/{key}/unlinked/{username}` | 默认分支能不能直接推送；移除一个对不上平台成员的账号 |

**推送通知**：新建仓库时在 Gitea 上登记通知，有人推送就发到 `POST /hooks/v1/{企业}/{仓库}`（集群内，网关不登记）。
本服务核对签名，只看默认分支，再转给系统参数 `push.targets` 里那个系统的地址：`{key, commit}`。只转一次，没送到不重试，
用仓库的系统要自己隔一阵问一次 `/repos/heads`。`push.callback_url` 空着就不登记；每个仓库的签名密钥由 `push_key` 算出来，不存库。

参数和返回见 `python -m atlas_coderepo openapi`。现在只有 Gitea 能用，GitLab、GitHub 回 409 `NOT_SUPPORTED`。

下面几个只收 `atlas`：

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

**运营接口**（`/ops/v1`，运营中心签名）：租户创建（什么都不用准备）、删除（分批删本租户的仓库登记、账号对应和实例，
实例上的东西一样不动）。

## 用户中心登记

代码里只用到下面的编码，不往用户中心写应用目录。由运营人员在运营中心「系统 → 应用管理」里录入，编码必须一致。

**应用**

| 编码 | 名称 | 英文名称 | 入口地址 | 说明 |
|---|---|---|---|---|
| `coderepo` | 代码仓库 | Code Repository | `/coderepo-ui/` | 开给需要管代码仓库的租户；应用范围内的人都能进（项目维护者不需要额外授权） |

**数据编码**

| 编码 | 名称 | 英文名称 | 说明 |
|---|---|---|---|
| `CodeRepoInstance` | 代码仓库实例 | Code repository instances | 按单个实例（数据 id = 实例 uuid）或「全部」授，取高的：只读看成员、账号、项目；读写管账号、公钥和所有项目的成员；Owner 还能换令牌、改设置、断开。接入新实例要「全部」读写 |

没有操作码。项目维护者能不能管某个项目的成员，按他在实例上的有效角色判（GitLab 维护者、GitHub/Gitea 管理员），
不在用户中心授。

★ 接入实例时，本服务把它登记成「代码仓库实例」的一条数据、接入的人是 Owner（用户中心规定数据的第一条授权
必须有 Owner），之后才能按单个实例授权；断开时删掉这条数据。

## 运营中心、KMS 登记

- 运营中心：系统 `coderepo`，能力 `lifecycle`，模块数据编码 `OpsCodeRepo`（`deploy/local/params/opscenter.json`）；
  运营密钥是 Secret `atlas-ops-keys` 的 `coderepo`（`secrets.sh` 建）。
- KMS：密钥 `coderepo.instance-credential`（实例的管理员令牌）和 `coderepo.account-token`（给账号分配的访问令牌），
  调用方都是 `coderepo`（加密、解密、换新），写在 `deploy/local/kms-keys.json`。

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
