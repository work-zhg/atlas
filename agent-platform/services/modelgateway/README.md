# atlas-modelgateway

模型平台：管理平台（登记模型、账号、Key、调用记录）和模型网关（按 Key 把调用转发给供应商）。

## 用户中心登记

代码里只有判断用到的编码（`atlas_modelgateway/auth.py`、`perms.py`），不往用户中心登记。下面这些由
运营人员在运营中心「应用目录」里录入；编码必须和这里一致，名称、角色怎么组合可以按需调整。

**应用**

| 编码 | 名称 | 说明 |
|---|---|---|
| `model-gateway` | 模型管理 | 登记模型、私有模型授权、API Key |

应用编码由配置 `ATLAS_MODELGW_UC_APP_CODE` 决定（默认 `model-gateway`）。

**操作码**

| 模块 | 编码 | 名称 |
|---|---|---|
| 模型 | `model:manage` | 登记、修改、删除模型；私有模型授权；客户端 Key |

**数据编码**

| 编码 | 名称 | 说明 |
|---|---|---|
| `Model` | 模型 | 一个模型一条：只读 = 使用（私有模型能选进自己的用户 Key）；Owner = 所有者 |

**建议的内置角色**

| 编码 | 名称 | 操作码 |
|---|---|---|
| `MODEL_ADMIN` | 模型管理员 | `model:manage` |

模型管理员还要在租户的用户中心里拿到数据权限「全部模型 · 所有者」，才能使用、分配全部模型。

## KMS 里的密钥

账号密钥、客户端 Key 原文交 KMS 加解密（`atlas_modelgateway/kms.py`，c4-model/kms/design-kms.html 接入 4）。
密钥和调用方由 `deploy/local/apply.sh` 按 `deploy/local/kms-keys.json` 建好（只加不减）；也可以在 kms-ui 里建。

| 密钥 | 存什么 | 调用方与操作 |
|---|---|---|
| `model.account` | 供应商账号的 API Key（`gw_account.secret_kms`） | `model-gateway`：加密、解密、换新；`llm`：解密 |
| `model.client-key` | 发给应用的客户端 Key 原文（`gw_api_key.secret_kms`） | `model-gateway`：加密、解密、换新 |

`model-gateway` 是管理平台和命令行（`ATLAS_MODELGW_UC_APP_CODE`），`llm` 是模型网关进程
（`ATLAS_MODELGW_KMS_GATEWAY_CALLER`）。KMS 地址是 `ATLAS_MODELGW_KMS_URL`。

- 网关的配置快照里只有密文，转发时才解，明文缓存 5 分钟：KMS 上停用版本、去掉 `llm`，最多晚 5 分钟生效；
  KMS 连不上时继续用 5 分钟内解过的，从没解过的账号这次调用失败、换下一条线路。
- 管理平台每天把旧版本加密的密文换成主版本的（定时任务 `modelgateway.kms_rewrap`）。
- 迁移期间新列为空才读旧列（`secret_cipher`、`secret`，旧主密钥 `ATLAS_MODELGW_SECRET_KEYS`）；
  `python -m atlas_modelgateway kms-migrate` 把旧列搬到新列（apply.sh 每次部署都跑，搬完一次以后都是 0 条）。
  下个版本删旧列、`crypto.py`、`encrypt-secrets` 和旧主密钥。
