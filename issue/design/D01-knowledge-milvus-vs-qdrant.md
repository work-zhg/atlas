# D01 · 知识库：图上是 Milvus 2.6，代码和部署都是 Qdrant

**严重程度**：高　**类型**：设计未实现


> **已处理（2026-12-22）**：决定先不迁 Milvus。C4 的知识库图和 `knowledge-intro.html` 已改回 Qdrant，并按现在的代码核对了分词、payload、collection 命名等细节。下面是处理前的记录，行号以提交 `212e865` 为准。

## 位置

- `c4-model/knowledge/container.html:132`
- `c4-model/knowledge/code-index.html:269`
- `agent-platform/services/knowledge/src/atlas_knowledge/index/vdb/__init__.py:1`
- `agent-platform/services/knowledge/pyproject.toml:24`
- `deploy/server/10-infra.yaml:203`

## 不一致的地方

提交 `49cc0c8`（2026-11-05，「知识库向量库改为 Milvus」）改了 C4 的容器图、组件图、代码图和 4 张时序图，`knowledge-intro.html` 也写 Milvus。

代码里没有任何 Milvus 引用：向量库工厂只有 `QDRANT`，依赖是 `qdrant-client`，部署的是 `qdrant:v1.19.1`，根 README 也写 Qdrant。

只有 `knowledge/deployment-112.html` 注明「向量库还是 Qdrant」；容器图没有标「目标模型」，读者会当成现状。

## 影响

排障、容量规划、备份方案都会按错误的组件来做。图里的一些设计依据（Milvus 内置 BM25、不能按条件改字段）对 Qdrant 不成立。

## 建议

先决定是否还迁 Milvus：
- **不迁**：把 9 张图和介绍页改回 Qdrant，重写相关设计决策。
- **要迁**：在图上标明「目标，尚未实施」，并单独立项。
