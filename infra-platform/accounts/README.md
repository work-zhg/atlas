# 账号管理（atlas_accounts）

每个服务用自己的账号连数据库、Redis 和对象存储，只碰得到自己的数据。账号照一份清单建，口令随机生成，直接写进各服务自己的 Secret，没有人经手。

清单是 [`deploy/local/config/accounts.yaml`](../../deploy/local/config/accounts.yaml)，加一个服务就加一段；写漏了 `make config-check` 会报。

## 有哪些账号

| 账号 | 谁用 | 能做什么 |
|---|---|---|
| `<服务>_owner` | 谁也登录不了 | 库和表归它，换运行账号时表的归属不用动 |
| `<服务>_migrate` | 只有做迁移的容器 | 建表、改表 |
| `<服务>_app_a`、`<服务>_app_b` | 服务自己，同一时间只用一个 | 读写自己的表，不能改表结构；换口令时两个轮流用 |
| `export_<名字>` | 数据平台 | 只读导出视图 |
| Redis 的 `<服务>` | 服务自己 | 只能碰清单里写的键和频道，不能清库、改设置、扫全部键 |
| 对象存储的 `<服务>_a`、`<服务>_b` | 用到对象存储的服务，同一时间只用一个 | 只能碰清单里写的目录；换口令时两个轮流用 |
| 对象存储的 `sandbox_a`、`langfuse_a` | 沙箱的挂载、Langfuse | 同上，不跟着每季度换口令 |

| Secret（`atlas-system`） | 内容 |
|---|---|
| `atlas-db-<服务>`、`atlas-redis-<服务>`、`atlas-oss-<服务>` | 运行账号，挂进服务的 `/etc/atlas-config/<服务>.secrets/` |
| `atlas-db-<服务>-migrate` | 迁移账号，只挂进迁移容器的 `/etc/atlas-migrate` |
| `atlas-accounts`、`atlas-storage-admin` | 数据库、Redis、对象存储的管理员口令，只有账号任务能读 |

## 怎么用

部署时 `apply.sh` 会跑一次 `apply`，每季度有定时任务换全部口令，平时不用管。要手动时：

```bash
deploy/local/accounts.sh check              # 只看：现状和清单哪里不一样
deploy/local/accounts.sh rotate report kms  # 换这几个服务的口令，不停服务
deploy/local/accounts.sh rotate --all       # 换全部
deploy/local/accounts.sh seal               # 收回公用账号（服务器部署完会自动跑）
deploy/local/accounts.sh seal --undo        # 放开：退回用公用账号的旧版本之前先跑
```

- **一次只跑一个。** 任务之间用数据库里的一把锁互斥，撞上了后来的会等。
- **做到一半断了，再跑一次 `apply` 就会收尾。** 它先看现状再改，已经对的不动。
- **本机开发不要 `seal`**：本机的服务和测试还用公用账号。

## 换口令为什么不用停服务

服务每次建新连接时重新读口令文件，所以换口令只要保证「新旧两个同时能用」一阵子。

1. 数据库：启用闲着的那个账号（比如 b），给它新口令，写进 Secret。
   Redis：给同一个账号加上第二个口令，写进 Secret。
   对象存储：和数据库一样，启用闲着的那个账号，写进 Secret。
2. 等 150 秒：K8s 把新的 Secret 送到每个 Pod，新建的连接都用新口令。
   对象存储没有长连接，每个请求现取口令，所以这时就能停用旧账号。
3. 等还在用旧账号的数据库连接自己收掉（连接最长用 30 分钟），再停用旧账号。

所以换一次最多要四十多分钟，期间照常部署不受影响。

旧连接一直收不完，任务会报出是哪个服务的哪个副本，旧账号先不停用。重启那个副本，再跑一次 `apply` 就停用了。

## 收回公用账号

所有服务都换成自己的账号以后，`seal` 做三件事：数据库管理员改用随机口令；不带账号连 Redis 的只许 `PING`；服务器上的向量库开始认口令（第一次要重启它，检索停几秒）。

- **连服务器上的库查问题**，不能再用 `atlas:atlas`。管理员口令在 Secret `atlas-accounts` 里。
- **退回旧版本**之前先 `seal --undo`，不然旧版本连不上。
- **向量库**只有知识库在用，所以只有一个口令（Secret `atlas-qdrant`），不跟着每季度换：它同一时间只认一个，换的时候检索会停几秒。要换就删掉这个 Secret，再跑一次 `deploy/server/deploy.sh app`，然后重启知识库。
- **Langfuse** 还在用数据库管理员账号，由 `deploy/server/deploy.sh` 把口令交给它。
- **Gitea** 用自己的账号 `gitea`，由 `deploy/server/gitea.sh` 建，口令在命名空间 `gitea` 的 Secret `gitea-db` 里，不跟着每季度换：它自己建表、改表，口令只在启动时读一次。要换就删掉这个 Secret，再跑一次 `gitea.sh`，然后重启 Gitea。

## 对象存储的目录怎么分

桶是大家共用的一个，靠目录分开。清单里每个服务写四样：能读写删的（`write`）、只能读的（`read`）、完全不能碰的（`deny`，压过前两样）、只能列出名字的（`browse`）。`{uuid}` 是一个编号。

- **`{uuid}/` 可能是租户，也可能是用户**，从名字上分不出来。所以各服务放在租户下的目录一律 `_` 开头（`_skills`、`_knowledge`），能写 `{uuid}/*` 的要把它们放进 `read` 或 `deny`。漏了 `make config-check` 会报。
- **沙箱的挂载不要改成只放行几个目录**：往没放行的地方写文件，命令显示成功，文件其实没存下来。
- **沙箱的挂载不跟着换口令**：挂载组件只在挂上时读一次，换了会让正开着的沙箱读不了文件。

## 测试

对象存储的测试用内存里的假 MinIO（`tests/fake_minio.py`），照策略判断每个请求许不许；策略在真的 MinIO 里收不收，它管不到。
