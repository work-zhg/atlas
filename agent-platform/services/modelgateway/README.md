# 模型平台（modelgateway）

模型平台：管理平台（登记模型、账号、Key、调用记录）和模型网关（按 Key 把调用转发给供应商）。同一个包两个
进程：`atlas-modelgateway` 和 `atlas-llmgateway`。设计见 `agent-platform/doc/design/model-gateway-design.html`，C4 图见 `c4-model/modelgateway/`。

## 在本机跑

```bash
make up                 # PostgreSQL、Redis
make modelgw-migrate
make modelgw-serve      # 管理平台 http://localhost:8090
make modelgw-gateway    # 另开一个终端：模型网关 http://localhost:8091
```

登记账号、发 Key 要 KMS 在跑。只调管理接口可以不起模型网关。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/modelgateway.yaml`，照 `config/modelgateway.example.yaml` 写；集群里 `deploy/local/config/modelgateway.yaml` |
| 系统参数（KMS、用户中心的地址，超时、重试、停机等多久） | 本机 `python -m atlas_modelgateway params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/modelgateway.json` |
| 机密 | 数据库、Redis 的账号，海外供应商的出网代理，旧主密钥：`deploy/services/modelgateway.yaml` 的 `secrets`。**供应商的 Key 不在这里**：在页面里填，交 KMS 加密存库 |

模型、单价、线路、账号都是业务数据，在页面里改，网关几秒内生效。

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 调模型失败 | 按编号查 `llmgateway` 的日志。每次调用在表 `gw_model_call` 有一条：`error_category` 是失败原因，`attempts` 是试过的每条线路和结果 |
| 账号标了「异常」 | 供应商那边的余额、Key。定时任务 `modelgateway.account_check` 每 5 分钟测一次，好了自己恢复；等不及就在账号页点「测试连接」 |
| 401、403 | 401 是 Key 停用、过期或写错；403 是这把 Key 没分配这个模型 |
| 429 | 提示里写着 Key 的，是它到了当月花费或每分钟次数的上限；写着模型正忙的，是供应商在限流 |
| 503「没有可用线路」 | 这个模型的线路都停用、冷却，或账号都异常 |
| 改了配置不生效 | Redis 连不连得上：网关靠它知道配置变了 |
| 账号密钥解不开 | 密钥 `model.account` 有没有给调用方 `llm` 授解密；KMS 停用版本最多晚 5 分钟影响到这里 |

## 用户中心登记

代码里只有判断用到的编码（`atlas_modelgateway/auth.py`、`perms.py`），不往用户中心登记。下面这些由
运营人员在运营中心「系统 → 应用管理」里录入；编码必须和这里一致，名称、角色怎么组合可以按需调整。

**应用**

| 编码 | 名称 | 英文名称 | 说明 |
|---|---|---|---|
| `model-gateway` | 模型管理 | Model Platform | 登记模型、私有模型授权、API Key |

应用编码由系统参数 `uc.app_code` 决定（默认 `model-gateway`，运营中心「系统参数」里改）。

**操作码**

| 模块 | 编码 | 名称 | 英文名称 |
|---|---|---|---|
| 模型 | `model:manage` | 登记、修改、删除模型；私有模型授权；客户端 Key | Models / Register, edit, and delete models; grant private models; manage client keys |

**数据编码**

| 编码 | 名称 | 英文名称 | 说明 |
|---|---|---|---|
| `Model` | 模型 | Models | 一个模型一条：只读 = 使用（私有模型能选进自己的用户 Key）；Owner = 所有者 |

**建议的内置角色**

| 编码 | 名称 | 英文名称 | 操作码 |
|---|---|---|---|
| `MODEL_ADMIN` | 模型管理员 | Model administrator | `model:manage` |

模型管理员还要在租户的用户中心里拿到数据权限「全部模型 · 所有者」，才能使用、分配全部模型。

## KMS 里的密钥

账号密钥、客户端 Key 原文交 KMS 加解密（`atlas_modelgateway/kms.py`，c4-model/kms/design-kms.html 接入 4）。
密钥和调用方由 `deploy/local/apply.sh` 按 `deploy/local/kms-keys.json` 建好（只加不减）；也可以在运营中心「系统 → 密钥管理」里建。

| 密钥 | 存什么 | 调用方与操作 |
|---|---|---|
| `model.account` | 供应商账号的 API Key（`gw_account.secret_kms`） | `model-gateway`：加密、解密、换新；`llm`：解密 |
| `model.client-key` | 发给应用的客户端 Key 原文（`gw_api_key.secret_kms`） | `model-gateway`：加密、解密、换新 |

`model-gateway` 是管理平台和命令行（系统参数 `uc.app_code`），`llm` 是模型网关进程
（系统参数 `kms.gateway_caller`）。KMS 地址是系统参数 `kms.url`。

- 网关的配置快照里只有密文，转发时才解，明文缓存 5 分钟：KMS 上停用版本、去掉 `llm`，最多晚 5 分钟生效；
  KMS 连不上时继续用 5 分钟内解过的，从没解过的账号这次调用失败、换下一条线路。
- 管理平台每天把旧版本加密的密文换成主版本的（定时任务 `modelgateway.kms_rewrap`）。
- 迁移期间新列为空才读旧列（`secret_cipher`、`secret`，旧主密钥是机密 `secret_keys`）；
  `python -m atlas_modelgateway kms-migrate` 把旧列搬到新列（apply.sh 每次部署都跑，搬完一次以后都是 0 条）。
  下个版本删旧列、`crypto.py`、`encrypt-secrets` 和旧主密钥。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-modelgateway -- …`）

```bash
python -m atlas_modelgateway migrate         # 部署时自动跑
python -m atlas_modelgateway model --help    # 登记模型、线路、单价
python -m atlas_modelgateway account --help  # 供应商账号
python -m atlas_modelgateway client-key ensure --help   # 给一个应用建 Key；已经有就沿用
python -m atlas_modelgateway smoke --help    # 用一把 Key 经网关真的调一次模型
python -m atlas_modelgateway refresh-keys    # 马上重算用户 Key 能用哪些模型；平时每 5 分钟自动算
```

## 测试

```bash
uv run pytest agent-platform/services/modelgateway/tests    # 数据库、Redis 在内存里，假供应商、LocalKms
```
