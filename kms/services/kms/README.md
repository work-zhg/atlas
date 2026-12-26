# 密钥管理服务（KMS）

平台统一的钥匙柜：替各应用加密、解密那些「存进库、用的时候又要拿回原文」的机密，密文留在应用自己的库里。
设计、原理、C4 图见 `c4-model/kms/design-kms.html`；界面原型 `agent-platform/doc/prototype/ops-console.html`。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_kms`（五个领域：access / crypto / keys / material / audit，入口 api/） | `kms/services/kms/` |
| 客户端库 `atlas_kmsclient`（应用引用它，不直接拼 HTTP） | `infra-platform/libs/kmsclient/` |
| 管理界面 kms-ui（Next.js，basePath `/kms-ui`） | `kms/web/` |
| 部署 | `deploy/services/kms.yaml`、页面在 `deploy/images.yaml` 的 `sites`；网关 `infra-platform/gateway/routes.yaml` |

## 在本机跑

```bash
make up                                       # PostgreSQL
uv run python -m atlas_kms root new r1 > ~/.atlas-kms-root   # 本机的根密钥，放在仓库外面
echo "root_keys_file: $HOME/.atlas-kms-root" >> config/kms.yaml
uv run python -m atlas_kms migrate
uv run python -m atlas_kms bootstrap deploy/local/kms-keys.json   # 建各应用要用的密钥
uv run python -m atlas_kms serve              # http://localhost:8110
```

根密钥文件换了，之前加密的都解不开。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/kms.yaml`，照 `config/kms.example.yaml` 写；集群里 `deploy/local/config/kms.yaml` |
| 系统参数（轮换周期、审计留多久、用户中心的地址） | 本机 `python -m atlas_kms params list` 看有哪些，`params seed -` 从标准输入写；部署后在 `/kms-ui` 右上角「…」的「参数设置」改。初始值 `deploy/local/params/kms.json` |
| 机密 | 数据库账号：`deploy/services/kms.yaml`；根密钥是 Secret `atlas-kms-root`，见下面的「根密钥」 |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 起不来，提示读不到根密钥 | Secret `atlas-kms-root` 在不在、格式对不对 |
| `ROOT_KEY_MISSING` | 包着这份材料的那把根密钥被从 Secret 里拿掉了，加回去；`root status` 看缺哪一把 |
| `NOT_GRANTED` | 调用方编码写错，或密钥上没给它这项操作：kms-ui 里看这把密钥的调用方 |
| `AUDIT_FAILED` | 审计写不进库，这次就不加解密。看数据库 |
| 别的系统一起报 `KMS_*` | 本服务的 Pod；解过的内容各系统会再用 5 分钟 |

## 接口

**加解密**（只在集群内，网关不登记）：`http://atlas-kms.atlas-system.svc.cluster.local:8110`，
请求头 `X-Caller-App` 写调用方编码；有 `X-Tenant-Id`、`X-Uid` 就记进审计。明文在线路上是 base64。

| 接口 | 请求 | 返回 |
|---|---|---|
| `POST /v1/encrypt` | `{key, plaintext}` | `{ciphertext, key, version}` |
| `POST /v1/decrypt` | `{ciphertext}` | `{plaintext, key, version}` |
| `POST /v1/rewrap` | `{ciphertext}` | `{ciphertext, version, rewrapped}` |
| `POST /v1/data-keys` | `{key}` | `{plaintext, ciphertext, version}` |

失败：401 `NO_CALLER`；403 `GATEWAY_CANNOT_CRYPT`、`NOT_GRANTED`（不在密钥上 / 没这项操作 / 编码拼错，不区分）、
`KEY_DISABLED`、`VERSION_UNUSABLE`（`details.state`）；400 `DECRYPT_FAILED`（不分原因）；413 `TOO_LARGE`；
503 `AUDIT_FAILED`（审计写不进去，这次不做）、`ROOT_KEY_MISSING`。

**管理**（经 API 网关 `/kms/v1/…`，网关写 `X-Uid`、`X-Tenant-Id`）：`/v1/me`、`/v1/keys…`、`/v1/audit…`、`/v1/root…`，
见 `api/keys.py`、`api/audit.py`、`api/root.py` 顶部。

## 用户中心登记

KMS 只按编码判断，不往用户中心写应用目录。下面这些由运营人员在运营中心「系统 → 应用管理」里录入，编码必须一致。

**应用**

| 编码 | 名称 | 入口地址 | 仅系统租户 |
|---|---|---|---|
| `kms` | 密钥管理 | `/kms-ui/` | ✔（别的租户的人 `can_access` 为假：只看数据编码的话，任何租户的管理员都能给自己授「密钥」） |

**数据编码**

| 编码 | 名称 | 说明 |
|---|---|---|
| `KmsKey` | 密钥 | 按单把密钥（数据 id = 密钥 uuid）或「全部」授，取高的：只读能看；读写能建（要「全部」读写）、轮换、改调用方、停用版本；Owner 能停用整把密钥、计划销毁、换根（要「全部」Owner） |

**操作码 / 内置角色**

| 模块 | 操作码 | 名称 | 内置角色 |
|---|---|---|---|
| 审计 | `kms:audit` | 查看密钥审计 | `KMS_AUDITOR` 密钥审计员（只含它；看的人不一定能改） |

录完后在用户中心给系统租户开通 `kms`，再由系统租户的管理员给人授「密钥」的级别或「密钥审计员」。

★ 在 kms-ui 里建密钥时，KMS 会把这把密钥登记成用户中心的数据对象、建的人是它的 Owner（用户中心规定
数据的第一条授权必须有 Owner），之后才能按单把密钥授权。运维命令 bootstrap 建的密钥不登记，只能靠「全部」的级别管。

## 根密钥

Secret `atlas-kms-root` 的 `root_keys`，以只读文件挂在 `/var/run/kms/root-keys`，一行一把 `编号=32 字节的 base64`，
第一把是当前的。`deploy/local/apply.sh` 只在 Secret 不存在时生成 `r1`，存在就不碰。

★ **丢了它，KMS 库里的材料全部解不开 = 所有应用存的密文都找不回来**：首次生成后把 Secret 离线备份一份。

换根：① `root new r2` 生成一行，加到 `root_keys` 最前面（旧的留着）→ ② 滚动重启 KMS → ③ kms-ui「根密钥」页
「重新包材料」（或 `root rewrap`）→ ④ 旧的包着 0 份后从 Secret 去掉，再滚动重启。

## 应用接入

```python
from atlas_kmsclient import KmsClient, LocalKms, RewrapJob

kms = KmsClient.http(KMS_URL, caller="mcp-gateway", headers=current_identity_headers)
row.secret_kms = await kms.encrypt("mcp.upstream", secret)  # 一行密文，原样存；另存末四位
token = (await kms.decrypt(row.secret_kms)).get_secret_value()  # 5 分钟缓存；KMS 不可用时用旧值
await RewrapJob(kms).run(rows, save)  # 轮换后每天换新（要「换新」授权）
kms = KmsClient(LocalKms())  # 测试：不连 KMS
```

先在 kms-ui 建密钥、写上调用方（= 应用出站写的 `X-Caller-App`），KMS 不用改。只需要校验、不需要取回原文的
（密码、平台发出去只用来比对的 Key）不进 KMS，存哈希。

## 运维命令（`kubectl -n atlas-system exec -i deploy/atlas-kms -- …`）

```bash
python -m atlas_kms migrate                 # Pod 的 initContainer 也会跑
python -m atlas_kms bootstrap - < keys.json # 按清单建密钥并写上调用方（幂等、只加不减）
python -m atlas_kms root status             # 根密钥：文件里有哪几把、各包着几份材料
python -m atlas_kms root new r2             # 生成一行新根密钥（运维加到 Secret 最前面）
python -m atlas_kms root rewrap             # 换根第 3 步（kms-ui「根密钥」页也能点）
```

清单：

```json
[
  {"code": "model.account", "purpose": "供应商账号的 API Key",
   "callers": {"model-gateway": ["encrypt", "decrypt", "rewrap"], "llm": ["decrypt"]}}
]
```

## 测试

```bash
uv run pytest -q kms/services/kms/tests          # 数据库是内存里的假的；假用户中心
uv run pytest -q infra-platform/libs/kmsclient/tests
```
