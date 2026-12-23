# D24 · 知识库服务的领域互相依赖，也没有仓储层

**严重程度**：中　**类型**：目标未实现（结构）

**处理（2026-12-23，分支 `refactor/align-c4`，未提交）**：四条反向依赖已去掉，由 import-linter 拦着；5 个仓储已建，接口层不再直接查库。
- 没做：图上还有约 39 个类没有同名类（如 `VectorIndex`、`Rebuilder`、`IngestionPipeline`、`Chunker`），功能在模块函数或别的类里。
- 仍直接查库的：知识库文档摘要同步（`document/doc_ok_sync.py`）、检索记录清理、增强缓存，以及检索里取文档名的两处（检索不能依赖文档领域）。

## 位置

- `c4-model/knowledge/code-index.html`
- `c4-model/knowledge/code-dataset.html`
- `agent-platform/services/knowledge/src/atlas_knowledge/dataset/datasets.py:26`
- `agent-platform/services/knowledge/src/atlas_knowledge/index/versions.py:39`
- `agent-platform/services/knowledge/src/atlas_knowledge/parse/pdf_layout.py:27`
- `agent-platform/services/knowledge/src/atlas_knowledge/index/loader.py:24`
- `agent-platform/services/knowledge/src/atlas_knowledge/api/ops.py:134`
- `agent-platform/services/knowledge/src/atlas_knowledge/api/search.py:191`

## 目标和现状

**依赖方向**：组件图上，「检索」依赖「向量索引」和「知识库」，「分段」依赖「向量索引」，都是单向。代码里多出了反方向的依赖：

| 图上没有的依赖 | 原因 |
|---|---|
| 知识库 → 检索 | 用检索里的字段定义和检索设置 |
| 向量索引 → 检索 | 用 `retrieval.filters` 判断字段索引类型 |
| 向量索引 → 分段 | 用 `segment.structure.path_text` |
| 解析 → 分段 | 用分段的私有函数 `_detect_cn_levels` |

**类**：9 张图的 81 个类里有 49 个没有同名实现，图上都标了现在的位置，多数是模块里的函数。5 个仓储一个都没有，SQL 分散在各服务里；接口层的 `api/ops.py`、`api/search.py` 也有几处直接查询。

## 影响

四个领域绕成一圈，改字段过滤会牵动建库、索引和检索；也没法单独测试或替换其中一个。

## 建议

1. 把 `FieldDef`、字段索引类型、检索设置的校验、`path_text`、标题层级识别移到一个不依赖任何领域的公共包，四条反向依赖就都没了。改动小，建议先做。
2. `api/ops.py`、`api/search.py` 里的查询移到服务里。
3. 仓储类不必为了对上图而补；决定不做就从图上去掉。
