# 部署配置

每个服务一个文件，部署新环境改这里。不用配环境变量。

| 要改什么 | 在哪里 |
|---|---|
| 数据库、Redis、对象存储、向量库的地址，连接池，遥测 | 这个目录的 `<服务>.yaml` |
| 数据库、Redis 的账号和权限 | `accounts.yaml`（说明见 [账号管理](../../../infra-platform/accounts/README.md)），口令自动生成，不用填 |
| 其他密码、密钥、令牌 | K8s Secret：`secrets.sh` 建好、挂成文件，**不写进这里**（会进 git） |
| 其他服务的地址、超时、并发等系统参数 | 初始值在 `../params/`，部署后在运营中心改 |

- 一个服务**能配哪些、哪些必填、默认值是多少**：看仓库根的 `config/<服务>.example.yaml`（按代码生成）。
- `__HOST_IP__`、`__PUBLIC_ORIGIN__` 这类占位由部署命令替换（值在 `apply.sh` 里算出来）；地址固定的环境直接写成真实地址。
- 集群里每个服务都监听 8080（`http_port`），别的服务用 `http://atlas-<进程>.atlas-system.svc.cluster.local:8080` 连它。
  代码里的默认端口各不相同，只给本机开发用：一台电脑上要同时起好几个。
- 改完跑 `make config-check`：名字写错、漏了必填项、把机密写进来，都会报出来。
- 部署命令建成 ConfigMap `atlas-config-<服务>`，挂到 Pod 的 `/etc/atlas-config`。内容变了会自动滚动重启。
- 名字写错或漏了必填项，服务起不来，日志里写明是哪几项。
- `<服务>-worker.yaml` 盖在 `<服务>.yaml` 上面，只给 worker 用。

机密挂在 `/etc/atlas-config/<服务>.secrets/<字段名>`，来自哪个 Secret 见 `deploy/services/<服务>.yaml` 的 `secrets`。
换数据库、Redis 的口令不用重启（用 `../accounts.sh rotate`）；换别的 Secret 要手动重启服务。
