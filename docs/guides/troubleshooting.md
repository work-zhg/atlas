# 出事先看哪里

所有后端服务通用的几步。某个服务特有的（常见现象、该看哪张表哪个任务）在它自己 README 的「出事先看哪里」。

下面的 `<服务>` 是部署名：Agent 服务是 `server`，模型网关是 `llmgateway`，其余和目录同名；全部页面在一个 Pod 里，叫 `pages`。命名空间都是 `atlas-system`。

## 1. 有编号：按编号查到底

页面报错带一个能复制的编号，接口错误里是 `request_id`，响应头是 `X-Request-Id`。一次请求经过的每个服务、它引出的后台任务，日志里都是同一个编号。

```bash
# 所有服务最近两小时的日志里找
for p in $(kubectl -n atlas-system get pods -o name); do
  kubectl -n atlas-system logs "$p" --all-containers --since=2h | grep <编号>
done
```

日志一行一件事，是 JSON：`ts`、`level`、`service`、`instance`、`msg`，出错时 `exc` 是调用栈。`ERROR` 要有人处理；`WARNING` 是自己恢复了，多了才有问题。

## 2. 没编号：先看活没活着

```bash
kubectl -n atlas-system get pods                               # 重启次数、卡在哪一步
kubectl -n atlas-system describe pod -l app=atlas-<服务>        # 起不来的原因在最后的 Events
kubectl -n atlas-system logs -l app=atlas-<服务> --previous     # 上一次是怎么死的
```

| 看到的 | 多半是 |
|---|---|
| `Init:Error`、`Init:CrashLoopBackOff` | 起来之前的那几步失败了。看是哪一步：迁移 `logs <Pod> -c migrate`，写系统参数的初始值 `logs <Pod> -c params` |
| 起来就退，日志里说「配置……」 | 启动配置写错或漏了必填项，日志里写明是哪几项。改 [deploy/local/config/](../../deploy/local/config/README.md) |
| 日志里说库比代码旧 | 迁移没跑。部署命令会自动跑；手动是 `python -m atlas_<服务> migrate` |
| `OOMKilled` | 内存上限在 [deploy/services/](../../deploy/services/)`<服务>.yaml` |
| `Running` 但不 `Ready` | 正在停机。就绪探针只看这个，**不查数据库和别的服务**：它是绿的不等于依赖都正常 |

## 3. 按错误码判断

| 错误码 | 意思 | 下一步 |
|---|---|---|
| `INTERNAL`（500） | 代码出错 | 按编号看 `exc` |
| `DB_BUSY`（503） | 数据库连接占满，等了还没等到 | 指标 `http_requests_in_progress` 是不是突然涨了；有没有慢查询；连接池大小在启动配置 `db_pool_size` |
| `DEPENDENCY_UNAVAILABLE`（502、503） | 它调的服务连不上 | 日志里有对方的地址。地址是系统参数，在运营中心「系统参数」里选这个系统查看 |
| 名字以 `_UNAVAILABLE`、`_UNREACHABLE` 结尾的 | 同上，前半截就是哪个服务 | 去看那个服务 |
| 突然大片 401、403 | 用户中心，或者网关验登录 | 先看 [用户中心](../../usercenter/services/usercenter/README.md) |

每个服务会回哪些错误码、各是什么意思：它包里 `errors.py` 的 `CATALOG`。

## 4. 看指标

每个 Pod 的 9464 端口，只在集群内：

```bash
kubectl -n atlas-system port-forward deploy/atlas-<服务> 9464 && curl -s localhost:9464/metrics
```

| 指标 | 看什么 |
|---|---|
| `http_requests_total`、`http_request_duration_seconds` | 哪个接口在报错、变慢 |
| `http_requests_in_progress` | 是不是堆住了 |
| `http_client_requests_total`、`http_client_duration_seconds` | 它调的哪个服务在报错、变慢 |
| `atlas_service_info` | 正在跑的是哪个版本 |

## 5. 最近改了什么

- **系统参数**：运营中心「系统 → 系统参数」有每次修改的记录，能回滚。改了几秒生效，标了「重启生效」的要等重启。
- **定时任务**：运营中心「系统 → 系统任务」看每个实例上次什么时候跑的、报了什么错。
- **发布**：`uv run --script scripts/release.py rollback <服务>` 退回上一版；数据库不往回退（[release.md](release.md)）。

重启之前先把日志存下来：Pod 换掉以后，旧日志就没了。
