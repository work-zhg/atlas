# D23 · 记忆服务没有按图拆分，几乎全部逻辑在一个 MemoryStore 里

**严重程度**：中　**类型**：目标未实现（结构）

**处理（2026-12-23，分支 `refactor/align-c4`，未提交）**：已按图拆成 `instance`、`content`、`revision`、`access` 四个包，`store.py` 已删；4 张图的类都有同名实现，规则可以不连数据库单独测（`tests/test_rules.py`）。

## 位置

- `c4-model/memory/code-content.html:153`
- `c4-model/memory/code-content.html:171`
- `c4-model/memory/code-content.html:233`
- `c4-model/memory/code-instance.html:187`
- `agent-platform/services/memory/src/atlas_memory/store.py:190`

## 目标和现状

目标分四个领域：记忆实例、主题与条目、修订历史、访问控制。每个领域有自己的应用服务、仓储和策略，修订历史通过 `ChangeJournal` 接口接入，主题与条目「不认识修订表」。

代码里是 `store.py`（1117 行）中的一个 `MemoryStore`：查实例、写条目、判先后、拆主题、记修订、撤销、清除都在里面，并且直接建 `Revision` 行。4 张图的 32 个类里有 23 个没有同名实现，4 个仓储一个都没有。

功能都在，图上也逐个写了现在对应的方法，所以这是重构没做，不是功能缺失。

## 影响

改「写入时判先后」会碰到同一个类里的撤销和清除，回归范围大；这些规则也没法脱离数据库单独测试。

## 建议

按风险从低到高拆：先把 `LatestWins`、`UndoGuard`、`SplitPlan` 这类纯规则抽成函数或小类，再拆修订历史，最后拆仓储。如果近期不改记忆服务，可以不动，只在图上标「未实现」。
