# 日志查询（logquery）

贴一个请求编号，搜出这一次请求在每个服务里留下的日志；也能按服务、时间、级别、文字查。只有平台方用，企业看不到它。和监控
告警是两个应用，只靠链接连着。

方案见 `agent-platform/doc/design/observability-design.html` 第 7 节，C4 图见 `c4-model/logquery/container.html`。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_logquery` | `logquery/services/logquery/` |
| 页面 | 监控告警「日志 → 日志查询」（`/logquery-ops-ui`）：`logquery/ops-web/` |
| 部署 | `deploy/services/logquery.yaml`，页面在 `deploy/images.yaml` 的 `sites`；`.env` 写 `ATLAS_ALERTING=on` 才装 |

日志在日志库 VictoriaLogs 里，本服务的库只记谁查了什么。日志库和采集器在 `deploy/local/70-observability.yaml`，由
`deploy/local/observability.sh` 部署；停了的话，查询会提示「日志库连不上」，业务不受影响。

## 在本机跑

```bash
make up                                       # PostgreSQL
uv run python -m atlas_logquery migrate
uv run python -m atlas_logquery serve         # http://localhost:8160
```

要真的查到日志，得有一个 VictoriaLogs，地址写在系统参数 `logs.base_url`（默认 `http://127.0.0.1:9428`）。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/logquery.yaml`，照 `config/logquery.example.yaml` 写；集群里 `deploy/local/config/logquery.yaml` |
| 系统参数 | 本机 `python -m atlas_logquery params list` 看有哪些；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/logquery.json` |
| 机密 | 只有数据库账号和运营接口的签名密钥：`deploy/services/logquery.yaml` 的 `secrets` |

## 出事先看哪里

通用的几步（看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。日志查询自己坏了，用 `kubectl logs`
看日志。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 「日志库连不上」 | 日志库的 Pod；系统参数 `logs.base_url` |
| 「不接受这次查询」 | 多半是超时：缩短时间范围，或调大 `query.timeout_s` |
| 编号查不到 | 编号是不是复制全了；这次请求是不是在日志保留期以前 |
| 只有一部分服务的日志 | 那个服务的日志采没采到：不带编号，按服务查一下最近的 |

## 查询怎么拼

页面上的条件只拼成固定的几种 LogsQL（`search/logsql.py`），人填的内容一律是带引号的文字，改不了查询本身：

| 条件 | 拼成 |
|---|---|
| 请求编号 | `request_id` 或 `caused_by` 整个相等：它引起的后台任务也查得出来；按时间从头排 |
| 文字 | 在说明 `_msg` 和报错堆栈 `exc` 里找，包含这一段就算，区分大小写；最新的在前 |
| 级别 | 把各家的写法归成错误、警告、信息三种 |

## 接口

`/ops/v1/logs/{search,volume,services,records}`，都是 `GET`，要运营中心签名，不经 API 网关。另有 `/ops/v1/configs`、`/jobs`。

查日志不改任何东西，在运营中心里「只读」就能查；日志里有所有企业的事，所以**每查一次记一笔**，点右上角的「查询记录」看。先记再查，
查不成也留得下。

## 登记

运营中心：系统 `logquery`，能力 `settings`、`jobs`、`log_query`，模块数据编码 `OpsLogQuery`。**可选**系统：地址（系统参数
`systems.logquery.base_url`）留空就当没部署。没有 `lifecycle`：这里没有一张表按企业分。

## 运维命令（`kubectl -n atlas-system exec -i deploy/atlas-logquery -- …`）

```bash
python -m atlas_logquery migrate        # Pod 的 initContainer 也会跑
python -m atlas_logquery params list
```

## 测试

```bash
uv run pytest logquery/services/logquery/tests
```

都是单元测试，日志库是进程内的替身：拼出来的 LogsQL 在真的 VictoriaLogs 上能不能跑，这里证明不了。
