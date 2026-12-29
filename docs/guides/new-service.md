# 新建一个后端服务

每个后端服务都建在服务底座 `atlas_servicekit` 上：读配置、日志、错误格式、指标、连库、起停由底座做，服务只写业务。照着[报表平台](../../report/services/report/)抄，它最完整；写代码的规则见 [backend.md](backend.md)。

下面用 `demo` 代表新服务的名字：包是 `atlas_demo`，发行名是 `atlas-demo`，部署名是 `demo`。

## 先想清楚

- **要不要单独一个服务**：有自己的数据、能独立发布、有别的系统要用它，才值得。只是某个服务的一块功能，就放进那个服务里分一个领域。
- **它不该知道什么**：业务服务之间不互相 import，只经 HTTP 调用。给几个系统共用的服务是底层，代码、表、接口里不出现上层的词（智能体、项目、告警规则），只记「是哪个系统的」；要通知上层，就按它登记的地址投递，不写死调谁。
- 先有方案设计和 C4 图，再写代码（[design-docs.md](design-docs.md)）。

## 目录

```
demo/services/demo/
├── README.md                 章节固定，见下面的「说明文件」
├── pyproject.toml
├── src/atlas_demo/
│   ├── __main__.py           声明 Service，登记命令
│   ├── settings.py           DemoSettings：部署配置 + param 字段
│   ├── params.py             CONFIG_KEYS：登记进应用配置的全部 key
│   ├── errors.py             本服务的错误，继承 AppError
│   ├── i18n.py               t = words("atlas_demo")：给用户看的文字都经过它
│   ├── locales/              zh-CN.json、en-US.json：每种语言一份词条
│   ├── wiring.py             组合根：把各领域装起来，外部依赖从这里注入（领域少时直接写在 app.py）
│   ├── api/                  只做 HTTP：取参数、调领域、拼响应；app.py、deps.py
│   ├── access/               认人、查权限（用 atlas_ucclient 问用户中心）
│   ├── <领域>/               一个领域一个包：model.py、repository.py、service.py
│   ├── ops/lifecycle.py      企业的创建、删除（运营中心调）
│   ├── db/                   base.py、models.py（汇总全部表）、session.py
│   └── migrations/           env.py、versions/
└── tests/
```

## 说明文件

每个服务的 `README.md` 章节都一样，换一个服务看不用重新找。〔查：[test_service_layout.py](../../scripts/tests/test_service_layout.py)，文件位置也查〕

| 顺序 | 章节 | 写什么 |
|---|---|---|
| 1 | 开头 | 一两句说清它干什么，链到设计和 C4 图；东西分在几处的列个表 |
| 2 | 在本机跑 | 能直接复制执行的命令，还要哪些服务在跑 |
| 3 | 配置在哪 | 启动配置、系统参数、机密分别在哪改 |
| 4 | 出事先看哪里 | 先链到[通用的几步](troubleshooting.md)，再列它特有的现象和先看什么 |
| 5 | 自己的章节 | 接口、用户中心登记、KMS 登记、系统参数…… |
| 6 | 运维命令 | `python -m atlas_demo` 的命令，注明哪些部署时自动跑 |
| 7 | 测试 | 怎么跑、哪些是假的 |

## 最少要写的代码

```python
# __main__.py
SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)
service = Service(
    "demo", settings=get_settings, schema=SCHEMA,
    keys=lambda _: CONFIG_KEYS, log_fields=tenant_log_fields,
)

@service.server()
def serve() -> Any:
    from .api.app import create_app
    return create_app()

if __name__ == "__main__":
    raise SystemExit(service.main())
```

```python
# settings.py
class DemoSettings(ServiceSettings):
    config_name = "demo"
    model_config = SettingsConfigDict(env_prefix="ATLAS_DEMO_")
    http_port: int = 8190
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_demo"
```

`create_app` 在函数里 import，跑迁移就不用装载整个应用；`embedded` 是公共库自带的表；`config_name` 对应配置文件 `demo.yaml`；`http_port` 是本机开发用的端口，挑一个没人用的（根 [README.md](../../README.md) 的服务表），集群里统一是 8080。

`create_app()` 里的顺序有讲究，照 [report 的 app.py](../../report/services/report/src/atlas_report/api/app.py)：

1. `lifespan`：登记应用配置 → `ServiceParams.start()` → 起定时任务、`watch_jobs` → `drain.running()`。
2. 自己的中间件、`drain.mount(app)`（探针）、业务路由、`OpsRoutes.mount(...)`（运营接口）。
3. 最后依次是 `install(app)`（请求号、访问日志、指标、错误翻译）和 `app.add_middleware(TenantIsolation)`。

## 要登记的地方

漏了哪一处会怎样，写在最后一列。

| # | 文件 | 写什么 | 漏了会怎样 |
|---|---|---|---|
| 1 | [pyproject.toml](../../pyproject.toml) | `[project] dependencies`、`[tool.uv.workspace] members`、`[tool.uv.sources]`，然后 `uv lock` | 装不上 |
| 2 | 同上 | import-linter：`root_packages`；加「不认识别的包」「别的包不认识它」两条规则（照 `atlas_report` 那两条） | 分层没人守 |
| 3 | 同上 | mypy 的 `files`、`mypy_path`，coverage 的 `source`，pytest 的 `testpaths` | 类型、覆盖率、测试不检查它 |
| 4 | [scripts/config_files.py](../../scripts/config_files.py) | `SERVICES` 加一行，跑 `make config` 生成 `config/demo.example.yaml` | 配置写错、迁移和模型对不上，都没人查 |
| 5 | [deploy/local/config/](../../deploy/local/config/) | `demo.yaml`：`http_port: 8080`、集群里的库、Redis 地址 | 起不来 |
| 6 | [deploy/local/params/](../../deploy/local/params/) | `demo.json`：和代码默认值不同的系统参数，多是别的服务的地址 | 连到本机地址 |
| 7 | [accounts.yaml](../../deploy/local/config/accounts.yaml) | 库名、连接数，要用的 Redis 键（`atlas:demo:*`）、对象存储目录 | `make config-check` 不过 |
| 8 | [deploy/services/](../../deploy/services/) | `demo.yaml`：进程、端口（`port: 8080`）、副本、内存、`ingress`、机密；能填什么见 [values.yaml](../../deploy/charts/service/values.yaml) | 不会部署 |
| 9 | [deploy/images.yaml](../../deploy/images.yaml) | `services` 加一行 `demo: {}` | 不构建镜像 |
| 10 | [docker-compose.yml](../../docker-compose.yml) | 本机建库的那一段（照 `atlas-report-initdb`） | 本机没有库 |
| 11 | [routes.yaml](../../infra-platform/gateway/routes.yaml) | 要经 API 网关对外的路径，一般只有 `/v1/`；`/ops/v1` 不登记 | 页面调不到 |
| 12 | [ratchet.json](../../scripts/ratchet.json) | 记下 `atlas_demo` 的覆盖率（以 CI 上打印的数为准） | 以后覆盖率掉了没人知道 |
| 13 | [packages/api-types/](../../packages/api-types/README.md) | 跑 `make api-types` 生成 `demo.d.ts` | CI 不过，前端没有类型可用 |

用到下面这些再加：

| 用到 | 登记 |
|---|---|
| 运营中心（开通企业、改系统参数） | [systems.py](../../opscenter/services/opscenter/src/atlas_opscenter/systems.py) 的 `SYSTEMS`、同目录 `settings.py` 的 `demo_url`、[opscenter.json](../../deploy/local/params/opscenter.json) 的地址、[secrets.sh](../../deploy/local/secrets.sh) 的运营密钥；系统参数、系统任务会自动出现在运营中心；还要别的运营页面时，见 [frontend.md](frontend.md) 的「运营页面」 |
| 用 KMS 加密 | [kms-keys.json](../../deploy/local/kms-keys.json)：密钥编码和调用方 |
| 用户中心的权限 | 操作码、数据编码由运营人员在运营中心录入；要录什么、英文名叫什么写进服务 README 的「用户中心登记」 |
| 给数据平台交数据 | 服务里的 `exports.py`，见[数据平台 README](../../dataplatform/services/dataplatform/README.md) |
| 前端 | 见 [frontend.md](frontend.md) 的「新建一个前端」 |

## 写完自查

- [ ] `python -m atlas_demo migrate`、`serve`、`config`、`openapi` 都能跑
- [ ] 每张业务表都继承 `TenantOwned`，`ops/lifecycle.py` 的 `purge_order` 列全了（子表在前）
- [ ] 每个接口都写明了返回类型
- [ ] 测试里有「甲企业看不到乙企业的数据」「删企业只删自己的」两条
- [ ] `make check`、`make migrations-check` 通过，`deploy/local/apply.sh plan` 里能看到它
- [ ] README 按上面的「说明文件」写全了
- [ ] C4 图放在 `c4-model/demo/`，每张表都画了，`make c4` 通过
- [ ] 根 [README.md](../../README.md) 和 [CLAUDE.md](../../CLAUDE.md) 的产品表加一行
