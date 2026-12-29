# 密钥管理服务（KMS）

平台统一的钥匙柜：替各应用加密、解密那些「存进库、用的时候又要拿回原文」的机密，密文留在应用自己的库里。
设计、原理、C4 图见 `c4-model/kms/design-kms.html`；界面原型 `agent-platform/doc/prototype/ops-console.html`。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_kms`（五个领域：access / crypto / keys / material / audit，入口 api/） | `kms/services/kms/` |
| 客户端库 `atlas_kmsclient`（应用引用它，不直接拼 HTTP） | `infra-platform/libs/kmsclient/` |
| 页面 | 运营中心「系统 → 密钥管理」（`/kms-ops-ui`）：`kms/ops-web/` |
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
| 系统参数（轮换周期、销毁等待期、审计留多久） | 本机 `python -m atlas_kms params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改，要「密钥管理运营」的 Owner。都用默认值，没有初始值文件 |
| 机密 | 数据库账号、运营接口的签名密钥：`deploy/services/kms.yaml`；根密钥是 Secret `atlas-kms-root`，见下面的「根密钥」 |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 起不来，提示读不到根密钥 | Secret `atlas-kms-root` 在不在、格式对不对 |
| `ROOT_KEY_MISSING` | 包着这份材料的那把根密钥被从 Secret 里拿掉了，加回去；`root status` 看缺哪一把 |
| `NOT_GRANTED` | 调用方编码写错，或密钥上没给它这项操作：在这把密钥的「授权应用」里看，没授权的请求也会提醒 |
| `AUDIT_FAILED` | 审计写不进库，这次就不加解密。看数据库 |
| 别的系统一起报 `KMS_*` | 本服务的 Pod；解过的内容各系统会再用 5 分钟 |

## 接口

**加解密**（只在集群内，网关不登记）：`http://atlas-kms.atlas-system.svc.cluster.local:8080`，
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

**管理**：`/ops/v1/keys…`、`/ops/v1/root…`、`/ops/v1/configs…`，只认运营中心的签名，不经 API 网关。页面经运营中心转发：
`/opscenter/api/systems/kms/proxy/…`。见 `api/keys.py`、`api/root.py`。

## 权限

权限由运营中心判断，KMS 自己不接用户中心。平台企业的管理员在用户中心给人授数据权限「密钥管理运营」（`OpsKms`），对全部密钥生效：

| 级别 | 能做什么 |
|---|---|
| 只读 | 看密钥、版本、授权应用、根密钥和系统参数 |
| 读写 | 再加上：新建、编辑、轮换密钥，改授权应用，停用、启用旧版本 |
| Owner | 再加上：停用、启用整把密钥，计划销毁、取消销毁，用当前根密钥重新加密，改系统参数 |

哪个接口要哪个级别写在 `opscenter/services/opscenter/src/atlas_opscenter/gateway.py`。

## 审计

每次加解密和管理操作都记一条（表 `kms_audit_event`），写不进去就不做这次操作；保留多久由系统参数 `audit.retention_days` 定。
没有审计页面，以后在报表平台看。密钥详情里的「最近解密」「最近加密」和未授权应用的提醒也取自这张表。

## 根密钥

Secret `atlas-kms-root` 的 `root_keys`，以只读文件挂在 `/var/run/kms/root-keys`，一行一把 `编号=32 字节的 base64`，
第一把是当前的。`deploy/local/apply.sh` 只在 Secret 不存在时生成 `r1`，存在就不碰。

★ **丢了它，KMS 库里的材料全部解不开 = 所有应用存的密文都找不回来**：首次生成后把 Secret 离线备份一份。

换根：① `root new r2` 生成一行，加到 `root_keys` 最前面（旧的留着）→ ② 滚动重启 KMS → ③ 密钥列表「…」→「根密钥」
点「使用当前根密钥重新加密」（或 `root rewrap`）→ ④ 旧的包着 0 份后从 Secret 去掉，再滚动重启。

## 应用接入

```python
from atlas_kmsclient import KmsClient, LocalKms, RewrapJob

kms = KmsClient.http(KMS_URL, caller="mcp-gateway", headers=current_identity_headers)
row.secret_kms = await kms.encrypt("mcp.upstream", secret)  # 一行密文，原样存；另存末四位
token = (await kms.decrypt(row.secret_kms)).get_secret_value()  # 5 分钟缓存；KMS 不可用时用旧值
await RewrapJob(kms).run(rows, save)  # 轮换后每天换新（要「换新」授权）
kms = KmsClient(LocalKms())  # 测试：不连 KMS
```

先在运营中心「系统 → 密钥管理」建密钥、写上调用方（= 应用出站写的 `X-Caller-App`），KMS 不用改。只需要校验、不需要取回原文的
（密码、平台发出去只用来比对的 Key）不进 KMS，存哈希。

## 运维命令（`kubectl -n atlas-system exec -i deploy/atlas-kms -- …`）

```bash
python -m atlas_kms migrate                 # Pod 的 initContainer 也会跑
python -m atlas_kms bootstrap - < keys.json # 按清单建密钥并写上调用方（幂等、只加不减）
python -m atlas_kms root status             # 根密钥：文件里有哪几把、各包着几份材料
python -m atlas_kms root new r2             # 生成一行新根密钥（运维加到 Secret 最前面）
python -m atlas_kms root rewrap             # 换根第 3 步（页面的「根密钥」里也能点）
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
uv run pytest -q kms/services/kms/tests          # 数据库是内存里的假的
uv run pytest -q infra-platform/libs/kmsclient/tests
```
