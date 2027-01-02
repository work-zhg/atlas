# 后端代码规范

标了「查」的由 `make check` 和后面写的命令检查，推送之前自己跑；其余靠写的人和审查的人。新建服务的步骤见 [new-service.md](new-service.md)。

## 分层

- **按领域分包**，一个领域里 `model.py`（表和值对象）、`repository.py`（查库）、`service.py`（规则）。`api/` 只做 HTTP，不写业务规则、不直接写 SQL。
- **业务服务之间不互相 import**，公共库不认识任何业务服务。〔查：`make arch`〕
- **不用 langchain / langgraph**。智能体的循环是自己的 `atlas_engine`，Agent 服务只认它的 `contracts`（类型）和 `runtime`（入口），不碰里面的 `kernel`。接新的模型协议就在 engine 的 `model` 里加一个适配器，别处不按协议名字分支。〔查：`make arch`、`make conventions`〕
- **外部依赖从 `wiring.py` 注入**，测试才能换成替身。
- **先找现成的**：下面这些公共库里有的，不再自己写一份。

| 要做的事 | 用 |
|---|---|
| 编号、当前时间、错误基类、游标分页、多语言的文字 | [atlas_base](../../infra-platform/libs/base/) |
| 连库、日志、指标、错误响应、调内部服务 | [atlas_servicekit](../../infra-platform/libs/servicekit/) |
| 按企业隔离数据 | [atlas_tenancy](../../infra-platform/libs/tenancy/) |
| 执行人写的 SQL，只查得到本企业的数据视图 | [atlas_dataviews](../../infra-platform/libs/dataviews/) |
| 问用户中心：授权快照、人和部门、数据权限 | [atlas_ucclient](../../infra-platform/libs/ucclient/) |
| 系统参数 | [atlas_appconfig](../../infra-platform/libs/appconfig/) |
| 定时任务 | [atlas_jobs](../../infra-platform/libs/jobs/) |
| Redis 客户端、共享名额 / 分布式锁 | [atlas_redis](../../infra-platform/libs/redis/) / [atlas_redislock](../../infra-platform/libs/redislock/) |
| 一个副本改了数据，通知别的副本 | [atlas_notices](../../infra-platform/libs/notices/) |
| 加密口令、令牌 | [atlas_kmsclient](../../infra-platform/libs/kmsclient/) |
| 运营接口（开通、关闭企业） | [atlas_opsapi](../../infra-platform/libs/opsapi/) |
| 连用户填的地址之前检查 | [atlas_netguard](../../infra-platform/libs/netguard/) |

## 表

- 主键是自增的 `id`，只在库内用；逻辑主键是 `xxx_uuid`（`uuid7()`）。**表之间的引用、接口、日志一律用 uuid**，不把自增 id 给出去。
- 业务表继承 `TenantOwned`，查询自动按当前企业过滤。没进入企业就查会直接报错；后台任务处理哪个企业，就先 `TenantScope.enter(...)`。
- 时间用 `UTCDateTime` 存 UTC，不猜本地时区。
- **迁移先加后删**：发布时新旧两版同时在跑，这一版只加列、加表，下一版再删。改名、改类型都拆成两步。CI 从空库迁移一遍，建出来的表要和模型一样。〔查：`make migrations-check`〕
- 表改了，C4 代码图里的那张表一起改；新表要画进去。〔查：`make c4`〕

## 查库、调接口

- **循环里不逐个查库、不逐个调接口**，`asyncio.gather` 也算。用批量；对方没有批量接口就先补一个。确实合不成一次的，在循环上面写明理由。〔查：`make conventions`〕

  ```python
  # 逐个：各台沙箱各自的 execd，合不成一次
  for sandbox in serving:
  ```

- **会增长的列表在服务端分页**，默认 20 条、有上限，同时返回总数。列表只返回列表要用的列，不带大字段。
- 请求的事务在响应发出之前提交：会话依赖写 `Depends(get_session, scope="function")`。漏了的话，前端拿到 200 时库里可能还没写进去。〔查：`make conventions`〕
- 调平台内部的服务用 `internal_client`（带请求号、记指标）；调外部的用 `observed_transport`。

## 接口

- **按功能分，不按调用方分**：没有「给网关的」「给内部的」两套同样的接口，服务不判断请求从哪来。要给外部智能体用，就登记到 MCP 网关，不在服务里自己开 MCP 端点。
- **身份只从请求头取**，由 API 网关写入，内网服务之间透传，不用服务账号和服务间令牌：

  | 请求头 | 意思 |
  |---|---|
  | `X-Tenant-Id` | 哪个企业 |
  | `X-Uid` | 谁在用 |
  | `X-Auth-Uid` | 按谁的权限判；没有就按 `X-Uid` |
  | `X-Caller-App` | 哪个应用在调 |

- **请求头名字不带产品名**：用 `X-Run-Id`，不用 `X-Atlas-Run`。
- **通用服务定位数据的键由参数传入**，不从请求头推断。例如记忆服务不假设「作用域就是当前用户」。
- **每个接口都写明返回什么**：前端的类型由它生成（[packages/api-types](../../packages/api-types/README.md)），没说清的字段前端就只能猜。〔查：`make api-types-check`〕

  | 情况 | 写法 |
  |---|---|
  | 返回一个对象 | `TypedDict`，名字以 `Out` 结尾，定义在用到它的路由前面；原来就用 `BaseModel` 的服务沿用 |
  | 某个字段可能没有 | `NotRequired[...]`。可能是空的写 `X \| None`，两件事不要混 |
  | 状态、类型这类固定几种取值 | 有枚举用枚举，没有的用 `type X = Literal[...]`，写在表的列上（`Mapped[X]`）或值对象上，接口直接用，不写成 `str` |
  | 数据权限的级别 | `atlas_ucclient` 的 `LevelName`、`GrantLevel` |
  | 存在库里的 JSON，老数据可能缺几项 | `Annotated[X, SkipValidation]`：按 `X` 给前端类型，不因为缺项报错。`X` 里没写的键不会发出去 |
  | 流式、文件、原样转发 | `response_class=...` |

- 改了接口就跑 `make api-types`，生成的文件和代码一起提交。

## 权限

- 操作码回答「能不能做这类事」，数据权限回答「对哪些数据、什么级别」。要「管理全部 xx」，用数据编码的整类授权，不加操作码。
- 人、角色、部门、授权都以用户中心为准，业务服务不按创建人、部门自己推断谁能看。
- API Key 能用什么，归发这把 Key 的系统自己记；用户中心只回答绑定的人还有没有效。不为 Key 在用户中心另建账号或数字员工。
- 企业停用、到期由用户中心返回无权限，业务系统不存企业状态，后台任务也不判断。

## 配置

| 是什么 | 放哪 | 谁改 |
|---|---|---|
| 连上库之前就要知道的、跟部署环境有关的 | `Settings` 的普通字段 → `<服务>.yaml` | 改代码仓库 |
| 业务参数：地址、超时、上限、开关 | `param()` 字段或 `ConfigKey` → 系统参数 | 运营中心，几秒生效 |
| 口令、签名密钥 | `SecretStr` 字段 → K8s Secret 挂成文件 | 运维 |
| 上游厂商的 Key、企业填的口令 | 库里只存 KMS 密文 | 页面上 |

- 不直接读环境变量。只能读的（别人规定的名字），上面写 `# 读环境变量：理由`。〔查：`make conventions`〕
- 改了 `Settings` 就跑 `make config`。〔查：`make config-check`〕
- 一份信息只有一个来源：前端要用的上限、选项由接口给，不在前端再写一遍。
- 缺数据就如实说缺，不编一个默认值顶上。

## 错误

- 业务错误继承 `AppError`：`code` 大写给程序看，`message` 给人看，写清楚怎么改。
- 每个错误码登记进服务 `errors.py` 的 `CATALOG`，写明什么时候出现、怎么处理。〔查：`make errors`，前端判断了没登记的也不过〕
- **先想用户能做什么**：能自己处理的（换模型、找管理员、改输入）说具体；处理不了的 5xx 一律只说「系统忙不过来了」，原文进日志。底座已经这么做，不要绕过。
- 说的是用户该怎么办的 5xx，把 `public` 设成 `True`。
- 依赖出错和「没有数据」要分开：对象存储连不上，不能当成文件不存在。

## 给用户看的文字

界面有中文和英文，以后还会加。**给用户看的话不直接写在代码里**，写成 key，每种语言一份词条。〔查：`make i18n`〕

```python
from ..i18n import t                                      # 每个包一个，i18n.py 里就一句 t = words("atlas_report")

raise Conflict("DATASET_IN_USE", t("dataset.inUse", name=name, count=len(boards)))
```

```json
"dataset.inUse": "{count} 个看板在用数据集「{name}」，不能删除",                          // locales/zh-CN.json
"dataset.inUse_one": "Dataset “{name}” is used by {count} dashboard and can't be deleted",  // locales/en-US.json
"dataset.inUse_other": "Dataset “{name}” is used by {count} dashboards and can't be deleted",
```

- **key 是 `哪一块.什么意思`**，只在自己的包里有效；各处都用得上的在 `atlas_base` 的 `common.*`。`t()` 的第一个参数只能直接写 key，不能是变量，变量逐个写出来，不用 `**`。
- 数量的变量叫 `count`，英文分 `_one`、`_other` 两句。英文用弯引号 “…”。
- `t()` 得到的是中文，同时记着 key 和变量，返回给用户时底座再换成他的语言。所以**中间不能把它弄成普通字符串**：

  | 要做的事 | 用 | 不用 |
  |---|---|---|
  | 拼成一句 | 整句写成一条词条，变量填进去；几段并列用 `joined`、`listed`、`lined` | `f"{a}{b}"`、`"、".join(...)` |
  | 取异常里的话 | `said(exc)` | `str(exc)` |
  | 截短 | `clipped(text, 200)` | `text[:200]` |
  | 接口返回 `BaseModel` 里的字段 | 类型写 `Said`、`SaidJSON` | `str`、`dict` |
  | 流式接口、后台任务、发消息 | 自己换：`localize(text, locale)`；整段换用 `with speaking(locale):` | 指望底座换 |

- **存进库的分两种**：系统产生、谁都会看的（失败原因、内置的名字），存 key 和变量，看的时候再换。JSON 列用 `SpokenJSON`；字符串列旁边加一列 `<列>_text`，用 `SpokenText` 配成一对。某个人自己操作产生的（新建时的默认标题），按他的语言存成普通文字：`localize(t(...))`。
- 登记到别的系统的名字，把每种语言一起交过去：`spelled(name=t(...))` 得到 `{"en-US": {"name": …}}`。读别人这样交来的用 `heard(answer, "message")`。
- 语言由 API 网关写在 `Accept-Language` 里，`current_locale()` 取；调内部服务自动带上。后台任务没有请求，问用户中心这个人的语言。
- **不翻译**：日志、命令行输出、只有开发和部署的人看得到的错误、给模型的提示词和工具结果、用户自己填的内容。
- 换语言不能改变程序的行为：不拿翻译出来的字做判断、当键、比较，用编码。

## 日志

- `ERROR` 要有人处理；`WARNING` 自己恢复了，多了就有问题；`INFO` 发生了一件业务上的事。用户填错了不算错误。
- 不记口令、令牌、请求正文、用户和智能体说了什么。机密用 `SecretStr`。

## 运行

- **不设到点结束的超时**：智能体运行、等审批、等用户回答都可能很久。只有「一直没有进展」才判为卡死。
- **进程随时会被停**：在跑的工作要能交给别的副本接着做，不靠进程内存记状态。
- 无状态、能多开副本：缓存、锁、名额放 Redis；进程内的缓存要有过期时间或收通知失效。

## 写法

- **用属性判断，不靠字符串长相**：不用 `startswith`、子串匹配、特殊值来猜「这是什么」，加一个有意义的字段或枚举。测试断言也一样。
- 命名说清楚它做什么，不用 `Gateway`、`Manager` 这类到处能用的词。
- **不写注释，也不写说明字符串（docstring）**，前端、CSS、Shell、Lua 一样。只留两种：
  - **工具要读的**：`# 逐个：`、`# 读环境变量：`、`# noqa`、`# type: ignore`、`# fmt: skip`；设置类字段上面的 `#:`（生成配置模板）；命令行拿来当帮助的说明；迁移文件开头的说明（alembic 读）；数据平台 `.sql` 开头的表定义；前端的 `// @ts-expect-error`、`{/* 未保存：… */}`，`.mjs` 里给类型检查看的 `@param`。
  - **接口函数的说明**：路由函数的 docstring，和会出现在接口文档、模型工具定义里的结构说明。
- 看不懂的代码靠改名字、拆函数解决。为什么这样写，写进提交说明或设计文档；不能违反的约束写成测试或检查。

## 测试

- **服务的 `tests/` 里只写单元测试，不连外部服务**。各部分连起来对不对、页面能不能用，写成集成测试用例，见 [integration-test.md](integration-test.md)。数据库、Redis 由 [unit_env.py](../../infra-platform/testing/unit_env.py) 换成内存里的替身，连别的地址一律失败；用户中心、KMS 用各服务 `tests/fakes.py` 和 `LocalKms`。
- 替身不执行 SQL：并发锁、排序规则、视图、已有数据时迁移对不对，单元测试看不出来（CI 只在空库上跑迁移），要在真的库上另外验证，并在提交说明里写明验过什么。
- 能抽成纯函数的先抽出来测。
- 类型错误一个都不许有（`make types`），覆盖率不许掉。〔查〕
- **发布前只跑受改动影响的测试**：改了一个包，用到它的包都跑，公共库改了就几乎全跑，依赖关系从 `uv.lock` 来。测试用到依赖里没写的包、读了包外面的文件，要在 [run_tests.py](../../scripts/run_tests.py) 的 `USES`、`READS` 里登记，没登记的不过。〔查〕
- 本机同样只跑受影响的：`make test SINCE=origin/main`，没提交的改动也算。
