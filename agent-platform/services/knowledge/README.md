# 知识库（knowledge）

把文档变成智能体能检索的内容：上传 → 解析 → 切段 → 算向量 → 入库，对话时按问题找回最相关的几段。
设计见 `agent-platform/doc/design/knowledge-set-design.html`、`knowledge-shared-collection-design.html`，C4 图见 `c4-model/knowledge/`。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_knowledge`（同一个包两个进程：接口 `serve`、入库 `worker`） | `agent-platform/services/knowledge/` |
| 页面 | Atlas 控制台「知识库」：`agent-platform/web/` |
| 智能体怎么检索 | Agent 服务直接调；CLI 智能体经 MCP 网关（`deploy/server/mcp-knowledge.yaml`） |
| 部署 | `deploy/services/knowledge.yaml` |

## 在本机跑

```bash
make up                                     # PostgreSQL、Redis、MinIO、向量库 Qdrant
uv run python -m atlas_knowledge migrate
uv run python -m atlas_knowledge serve      # http://localhost:8050
uv run python -m atlas_knowledge worker     # 另开一个终端：不起它，文档会一直停在「排队中」
```

第一次用本地向量模型时会下载模型文件。直接调接口要自己带 `X-Uid`、`X-Tenant-Id`。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/knowledge.yaml`，照 `config/knowledge.example.yaml` 写；集群里 `deploy/local/config/knowledge.yaml` |
| 系统参数（用哪个向量模型、重排模型，检索超时，一批入库多少） | 本机 `python -m atlas_knowledge params list` 看有哪些，`params seed -` 从标准输入写；部署后在 `/knowledge-ops-ui` 的「系统参数」改。初始值 `deploy/local/params/knowledge.json` |
| 机密 | 数据库、Redis、对象存储的账号，向量库的口令：`deploy/services/knowledge.yaml` 的 `secrets` |

入库进程多读一份 `deploy/local/config/knowledge-worker.yaml`，盖在 `knowledge.yaml` 上面。

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 文档一直「排队中」 | 入库进程在不在：`kubectl -n atlas-system get pods -l app=atlas-knowledge-worker` |
| 停在「解析中」「切段中」「建索引中」 | 入库进程的日志。它中途被杀也不用管：定时任务 `knowledge.ingest_sweep` 会重新投递 |
| 文档失败 | 文档列表里写了原因；大批失败多半是向量模型调不通，再看入库进程的日志 |
| 检索不到刚传的内容 | 文档是不是已完成、有没有停用；再用知识库的「检索测试」看每段的得分 |
| 检索慢 | 检索记录里有每一步的耗时：算问题的向量、查向量库、重排 |
| 向量库的内存一直涨 | 换过向量模型的库留着旧表：先跑 `share-collections`，确认没问题再跑 `drop-old-collections` |

## 接口

| 组 | 路径 | 给谁 |
|---|---|---|
| 知识库、文档、分段、索引版本 | `/v1/datasets…`、`/v1/documents…`、`/v1/index-versions…` | 控制台，经 API 网关 |
| 知识集 | `/v1/knowledge-sets…` | 控制台 |
| 检索 | `/v1/retrieve`、`/v1/hit-testing…` | Agent 服务、MCP 网关；检索测试页 |
| 运营 | `/ops/v1/…` | 知识库运营：开通删除企业、用量份额、系统参数、系统任务 |

请求头都要有 `X-Uid`、`X-Tenant-Id`。

## 用户中心登记

它属于 Atlas 应用，用的操作码 `kb:create`、数据编码 `AtlasKnowledgeBase` 列在 [Agent 服务的登记](../agent/README.md)里。
权限只到库：公有的库人人能读，私有的看数据权限，没有单篇文档的权限。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-knowledge -- …`）

```bash
python -m atlas_knowledge migrate                 # 部署时自动跑
python -m atlas_knowledge share-collections       # 把老的库搬进共用的向量表；后台拷，可以重复跑
python -m atlas_knowledge drop-old-collections    # 列出搬完以后不用的旧表；加 --yes 才删，删了就退不回旧版本
python -m atlas_knowledge backfill-keywords       # 给老数据补上重排用的关键词；只补缺的
python -m atlas_knowledge sync-doc-ok             # 按库里的文档状态重写向量库里的「可检索」标记
```

## 测试

```bash
uv run pytest agent-platform/services/knowledge/tests    # 数据库、Redis、向量库、模型都是假的
```

检索得准不准由评测看：[bench](../../bench/README.md)。
