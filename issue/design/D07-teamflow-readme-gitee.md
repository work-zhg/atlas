# D07 · TeamFlow README 描述的是已经删掉的 Gitee 方案（已修）

> **已修**：teamflow/README.md、usercenter/README.md 重写，补 usercenter 服务 README；Makefile 里已经不存在的 tf-worker、ops-bootstrap 去掉。

**严重程度**：高　**类型**：文档过期

## 位置

- `teamflow/README.md:10`
- `teamflow/README.md:31`
- `teamflow/README.md:111`
- `teamflow/README.md:118`

## 不一致的地方

README 用大量篇幅写 Gitee 产物仓库、成员绑定 Gitee、`ATLAS_TF_GITEE_*` 等环境变量，以及 `atlas_proxy.py`、`repo_host.py`、`bus.py`、`NodeConversation.tsx`。

代码里除一个迁移脚本外已没有 Gitee，上述文件都不存在。现在用的是流程空间、流程表单，对话由前端直连 Atlas。引用的 `prototype/teamflow/docs/` 目录也没有。

`c4-model/teamflow/` 是新的，两者矛盾。

## 影响

照 README 部署，会去配一批不起作用的变量，也找不到对应的文件和页面。

## 建议

按 `c4-model/teamflow/design-teamflow.html` 重写。用户中心 README 引用的 `prototype/usercenter/docs/` 同样不存在，一并改。
