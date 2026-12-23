# 账号管理（atlas_accounts）

每个服务用自己的账号连数据库和 Redis，只碰得到自己的数据。账号照一份清单建，口令随机生成，直接写进各服务自己的 Secret，没有人经手。

清单是 [`deploy/local/config/accounts.yaml`](../../deploy/local/config/accounts.yaml)，加一个服务就加一段；写漏了 `make config-check` 会报。

## 有哪些账号

| 账号 | 谁用 | 能做什么 |
|---|---|---|
| `<服务>_owner` | 谁也登录不了 | 库和表归它，换运行账号时表的归属不用动 |
| `<服务>_migrate` | 只有做迁移的容器 | 建表、改表 |
| `<服务>_app_a`、`<服务>_app_b` | 服务自己，同一时间只用一个 | 读写自己的表，不能改表结构；换口令时两个轮流用 |
| `export_<名字>` | 数据平台 | 只读导出视图 |
| Redis 的 `<服务>` | 服务自己 | 只能碰清单里写的键和频道，不能清库、改设置、扫全部键 |

| Secret（`atlas-system`） | 内容 |
|---|---|
| `atlas-db-<服务>`、`atlas-redis-<服务>` | 运行账号，挂进服务的 `/etc/atlas-config/<服务>.secrets/` |
| `atlas-db-<服务>-migrate` | 迁移账号，只挂进迁移容器的 `/etc/atlas-migrate` |
| `atlas-accounts` | 数据库、Redis 的管理员口令，只有账号任务能读 |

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
2. 等 150 秒：K8s 把新的 Secret 送到每个 Pod，新建的连接都用新口令。
3. 等还在用旧账号的连接自己收掉（连接最长用 30 分钟），再停用旧账号、去掉旧口令。

所以换一次最多要四十多分钟，期间照常部署不受影响。

旧连接一直收不完，任务会报出是哪个服务的哪个副本，旧账号先不停用。重启那个副本，再跑一次 `apply` 就停用了。

## 收回公用账号

所有服务都换成自己的账号以后，`seal` 做两件事：数据库管理员改用随机口令；不带账号连 Redis 的只许 `PING`。

- **连服务器上的库查问题**，不能再用 `atlas:atlas`。管理员口令在 Secret `atlas-accounts` 里。
- **退回旧版本**之前先 `seal --undo`，不然旧版本连不上。
- **Langfuse** 还在用数据库管理员账号，由 `deploy/server/deploy.sh` 把口令交给它。
