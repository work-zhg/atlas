# 运营中心（opscenter）

平台方用的后台：开通、停用、关闭企业，自助注册，开通模板，各系统的系统参数和系统任务，操作审计。只属于一个系统的页面（模型市场、
技能市场、数据任务……）由那个系统自己做（`/<编码>-ops-ui`），也在运营中心的菜单里；运营服务负责登录、判权限、替它们转发。
设计和 C4 图见 `c4-model/opscenter/design-opscenter.html`。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_opscenter` | `opscenter/services/opscenter/` |
| 页面 opscenter-ui | `opscenter/web/` |
| 各系统自己的运营页面 | `<产品>/ops-web/`；菜单和共用的底子在 `packages/ops-ui/` |
| 有哪些系统、各有什么能力 | `src/atlas_opscenter/systems.py` |
| 部署 | `deploy/services/opscenter.yaml`；全部页面在 `deploy/images.yaml` 的 `sites` |

★ 它不连别的系统的库：每件事都经那个系统的运营接口 `/ops/v1`，请求带签名。

## 在本机跑

```bash
make up                      # PostgreSQL
make ops-migrate
make ops-serve               # http://localhost:8100
make ops-web-dev             # 运营中心的页面
make ops-ui-dev SYS=skill    # 某个系统自己的运营页面，SYS 是系统编码
```

登录要用户中心，而且人要在系统租户里。系统租户只有一个：用户中心的 `bootstrap-system` 新建，`move-system` 换成已有的企业，见 [用户中心](../../../usercenter/services/usercenter/README.md)。
要操作哪个系统，那个系统也要在跑，两边的运营密钥一致。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/opscenter.yaml`，照 `config/opscenter.example.yaml` 写；集群里 `deploy/local/config/opscenter.yaml` |
| 系统参数（各系统的地址） | 本机 `python -m atlas_opscenter params list` 看有哪些，`params seed -` 从标准输入写；部署后在 `/opscenter-ui` 的「系统参数」改。初始值 `deploy/local/params/opscenter.json` |
| 机密 | 数据库账号、各系统的运营密钥 `system_keys`（JSON `{系统编码: 密钥}`）：Secret `atlas-ops-keys`，由 `secrets.sh` 建，各系统自己的 `ops_api_key` 也从这里取 |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 登录后说「还没有开通运营中心」 | 这个人不在系统租户里，或应用目录还没同步进用户中心：跑一次 `sync-catalog` |
| 开通企业停在某一步 | 企业详情里的步骤：哪个系统、什么原因。修好以后会自动重试，等不及就点「立即重做」；做完的步骤不会再做一遍 |
| `UPSTREAM_UNAVAILABLE` | 系统参数 `systems` 里那个系统的地址，以及它有没有在跑 |
| `UPSTREAM_REJECTED` | 对方不同意：多半是签名密钥两边不一样，或两台机器的时间差太多 |
| `MODULE_FORBIDDEN` | 这个人没有那个模块的权限，由系统租户的管理员在用户中心里授 |
| 操作一直「进行中」 | 执行它的实例没了，定时任务 `opscenter.operation_sweep` 会接着做 |

## 接口

经 API 网关 `/opscenter/api/…`，网关写 `X-Uid`、`X-Tenant-Id`；只认系统租户的人，每个接口再看模块权限。

| 路径 | 内容 |
|---|---|
| `/api/me` | 当前的人、能用哪些模块 |
| `/api/tenants…`、`/api/operations…` | 企业的开通、停用、关闭，每一步做到哪 |
| `/api/signup/…`、`/api/setup/items` | 自助注册的设置和记录，新企业的初始化项 |
| `/api/v1/signup…` | 注册页用的，**不用登录**：按 IP 限频、每天有总数上限 |
| `/api/systems…` | 接入了哪些系统；`…/proxy/…` 转发到那个系统的运营接口，只放行登记过的路径 |
| `/api/audit…` | 谁在什么时候做了什么 |

## 登记

- **用户中心**：不用手动录。启动后自动把自己的应用目录写进去、开通给系统租户；每个系统一个模块数据编码（`OpsAtlas`、`OpsReport` 等，在 `systems.py`），给人授「全部」的只读、读写、Owner。
- **接一个新系统**：见 [新建一个后端服务](../../../docs/guides/new-service.md) 的「要登记的地方」。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-opscenter -- …`）

```bash
python -m atlas_opscenter migrate        # 部署时自动跑
python -m atlas_opscenter sync-catalog   # 马上把应用目录同步进用户中心；平时定时补
```

## 测试

```bash
uv run pytest opscenter/services/opscenter/tests    # 数据库在内存里，假用户中心、假系统
```
