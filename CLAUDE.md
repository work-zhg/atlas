# Atlas

企业内部的智能体平台，和它平级的几个产品放在同一个仓库：Python 后端（uv workspace）+ Next.js 前端（pnpm workspace），都跑在 K8s 上。

这份文件是索引。**动手之前，先按下面的表读对应的文档**；这里只写红线和常用命令，细节都在被链接的文档里。

## 做什么事，先读哪份

| 要做的事 | 先读 |
|---|---|
| 新建一个后端服务 | [docs/guides/new-service.md](docs/guides/new-service.md) |
| 写、改后端代码（表、接口、配置、错误、测试） | [docs/guides/backend.md](docs/guides/backend.md) |
| 写、改前端页面 | [docs/guides/frontend.md](docs/guides/frontend.md) |
| 写集成测试用例（页面、接口、压测） | [docs/guides/integration-test.md](docs/guides/integration-test.md) |
| 审查代码或设计、排查存量问题 | [skills/code-design-review/SKILL.md](skills/code-design-review/SKILL.md)，本项目的**审查规则**在 [docs/guides/review.md](docs/guides/review.md) |
| 写方案设计、原理说明、原型 | [docs/guides/design-docs.md](docs/guides/design-docs.md) |
| 画 C4 图（架构、类图、时序图、部署图） | [skills/c4-model/SKILL.md](skills/c4-model/SKILL.md) |
| 提交、合并、部署 | [docs/guides/release.md](docs/guides/release.md) |
| 线上报错、服务起不来 | [docs/guides/troubleshooting.md](docs/guides/troubleshooting.md)，再看那个服务的 README |
| 改启动配置 | [deploy/local/config/README.md](deploy/local/config/README.md) |
| 改系统参数的初始值 | [deploy/local/params/README.md](deploy/local/params/README.md) |
| 改数据库、Redis、对象存储的账号和权限 | [infra-platform/accounts/README.md](infra-platform/accounts/README.md) |
| 给数据平台加导出视图、加工表 | [dataplatform/services/dataplatform/README.md](dataplatform/services/dataplatform/README.md) |
| 跑评测 | [agent-platform/bench/README.md](agent-platform/bench/README.md) |
| 起本机环境 | [README.md](README.md) 的「Local development」 |

## 产品在哪

| 产品 | 目录 | 架构图 |
|---|---|---|
| Agent 平台：Agent 服务、技能、知识库、记忆、MCP 网关、模型平台、设备网关 | [agent-platform/](agent-platform/) | [c4-model/agent/](c4-model/agent/) 等同名目录 |
| 用户中心：登录、组织、权限 | [usercenter/](usercenter/README.md) | [c4-model/usercenter/](c4-model/usercenter/) |
| AI TeamFlow：智能体参与的流程 | [teamflow/](teamflow/README.md) | [c4-model/teamflow/](c4-model/teamflow/) |
| 运营中心：开通企业、系统参数 | [opscenter/](opscenter/) | [c4-model/opscenter/](c4-model/opscenter/) |
| 密钥管理 KMS | [kms/](kms/services/kms/README.md) | [c4-model/kms/](c4-model/kms/) |
| 代码仓库 | [coderepo/](coderepo/services/coderepo/README.md) | [c4-model/coderepo/](c4-model/coderepo/) |
| 报表平台 | [report/](report/services/report/README.md) | [c4-model/report/](c4-model/report/) |
| 消息服务：机器人在这里创建，各系统选用它收发消息 | [message/](message/services/message/README.md) | [c4-model/message/](c4-model/message/) |
| Wiki：企业的文件库，文件存在 Git 仓库里 | [wiki/](wiki/services/wiki/README.md) | [c4-model/wiki/](c4-model/wiki/) |
| 数据平台 | [dataplatform/](dataplatform/services/dataplatform/README.md) | [c4-model/dataplatform/](c4-model/dataplatform/) |
| 监控告警 | [monitoring/](monitoring/services/monitoring/README.md) | [c4-model/monitoring/](c4-model/monitoring/) |
| 日志查询 | [logquery/](logquery/services/logquery/README.md) | [c4-model/logquery/](c4-model/logquery/) |
| 公共库、API 网关 | [infra-platform/](infra-platform/) | [c4-model/infra-platform/](c4-model/infra-platform/)、[c4-model/apigateway/](c4-model/apigateway/) |
| 前端共享包 | [packages/](packages/) | |

服务底座 `atlas_servicekit`（每个后端服务都用）的原理见 [design-service-foundation.html](c4-model/infra-platform/design-service-foundation.html)。

## 写功能的顺序

**画 C4 → 写代码 → 单元测试 → 页面用例和接口用例。** 前一步做完再做下一步：

1. 方案评审通过以后，先画 C4 图，没做的标成「还没有实现」；写完代码去掉标记。
2. 写完代码就补单元测试并跑过，再写页面用例、接口用例和它们的测试代码。
3. 页面用例和接口用例在**部署以后**跑，用来验证这次部署。先跑冒烟用例，过了再跑这次改到的产品的全部用例。
4. 冒烟用例只挑核心流程，在用例里标 `smoke: true`，见 [integration-test.md](docs/guides/integration-test.md) 的「冒烟用例」。

## 红线

1. **没让提交、推送、部署，就不做。** 部署一律先合并到 `main`，不在特性分支上部署。
2. **不用 `git stash`、`checkout -- 文件`、`restore`、`reset` 动工作区**：里面常有别人没提交的改动。要对照改前改后，用单独的 worktree。
3. **不对整个目录跑 `ruff format`**，只格式化自己改的文件。
4. **循环里不逐个查库、调接口**（`gather` 也算），用批量；会增长的列表在服务端分页。`make conventions` 会查循环。
5. **业务参数做成系统参数**，不加环境变量；启动配置只放连上库之前就要知道的和部署相关的，机密挂成文件。
6. **智能体运行、等审批、等用户回答都不设到点结束的超时**；断线、重启以后要能接着跑。只允许「一直没有进展」的卡死检测。
7. **单元测试不连数据库、Redis 或任何外部服务**，用 [infra-platform/testing/](infra-platform/testing/) 里的替身。
8. **角色（操作码）管「能不能做这类事」，数据权限管「对哪些数据」**，两样不混用，不加「管理全部 xx」的操作码。
9. **企业状态只归用户中心**：业务系统不存、不问，停用以后由用户中心返回无权限。
10. **不用 langchain / langgraph**，智能体的循环是自己的 `atlas_engine`，Agent 服务只认 engine 的 contracts 和 runtime；模型协议的名字只在 engine 的适配器里出现。`make arch`、`make conventions` 会查。
11. **密钥、口令、服务器地址不进仓库**（仓库是公开的）。示例和原型里的假密钥用 `demo_`、`sec_` 开头，不用真实厂商的前缀，否则推送会被拦。
12. **本机 K8s 里已经有 Agent 服务时，不要在宿主机上用同一个库再起一个**：它会接走在跑的任务、参与回收 Pod。只调接口就在 `config/agent.yaml` 里写 `server_role: api`。
13. **代码里不写注释**，只留两种：工具要读的、接口函数的说明。哪些算见 [backend.md](docs/guides/backend.md) 的「写法」。

## 常用命令

```bash
make sync                      # 装 Python 依赖；前端用 make web-install
uv run pytest <一个测试目录>     # 一次只跑一个目录：各服务的 conftest.py 同名，放一起会互相顶掉
make test                      # 全部测试，一个目录一个进程、几个同时跑；只跑受影响的：make test SINCE=origin/main
make lint arch conventions     # 格式、依赖方向、项目约定
make types                     # 类型检查，不许有错误
make api-types                 # 改了接口以后重新生成前端用的类型，和代码一起提交
make config                    # 改了 Settings 以后重新生成 config/*.example.yaml
make i18n                      # 改了给用户看的文字：代码里的 key 和中英文词条要对得上
make check                     # 上面这些检查加测试，合并前跑一遍
make images                    # 发布：本机检查 main 上最新的提交，过了才让 GitHub 构建镜像
make itest-cases               # 改了集成测试用例以后重新生成 cases.html，和用例一起提交
make c4                        # 改了表、类、文件名：C4 图要和代码一致
make migrations-check          # 改了表：从空库迁移一遍，和模型比（要先 make up）
make alerts-check              # 改了基础告警、监控看板、消息模板：用假数据算一遍（要 Docker）
```

## 文档放哪

| 内容 | 位置 |
|---|---|
| 开发指南（怎么做事） | [docs/guides/](docs/guides/) |
| 方案设计 | [agent-platform/doc/design/](agent-platform/doc/design/) |
| 页面原型 | [agent-platform/doc/prototype/](agent-platform/doc/prototype/) |
| 集成测试用例 | `<产品>/itest/`，例如 [agent-platform/itest/](agent-platform/itest/product.yaml) |
| C4 图和跨组件设计的总入口页 | [c4-model/](c4-model/) |
| 一个服务怎么跑、怎么登记、怎么运维 | 服务自己的 `README.md` |

规则变了就改对应的指南，不在这里重复写。链接失效会让 `scripts/tests/test_docs_links.py` 失败。
