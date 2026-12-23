# 12 · 几个会增长的列表一次返回全部，也没有注明理由

**级别**：P2

## 位置

- `agent-platform/services/agent/src/atlas_agent/repositories/agent.py:99`
- `agent-platform/services/skill/src/atlas_skill/versions/service.py:430`
- `usercenter/services/usercenter/src/atlas_usercenter/perm/service.py:481`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/api/admin.py:339`（现已拆到 `api/keys.py` 等）
- `agent-platform/services/knowledge/src/atlas_knowledge/api/sets.py:35`
- `coderepo/services/coderepo/src/atlas_coderepo/accounts/service.py:318`
- `teamflow/services/teamflow/src/atlas_teamflow/inbox/service.py:65`

## 现状

按影响排序：

1. **智能体历史版本**：每个版本带完整 `spec`（含系统提示词）。版本随发布不断增加。
2. **技能列表**：返回全部技能 × 全部版本，每个版本还带文件清单。
3. **代码仓库的未匹配账号 / 邮箱候选**：每次打开都从代码平台拉全部用户，再在内存里比对。
4. **岗位、模型、知识集列表**：全部返回，前端本地筛选。
5. **TeamFlow 通知**：固定取最近 50 条，没有翻页；未读数按全部算，可能大于能看到的条数。

项目里其他不分页的列表大多写了「不分页：理由」，这些没有。

## 影响

数据增多后页面变慢。历史版本和技能最明显，因为每行都很大。

## 建议

- 历史版本：列表只返回版本号、时间、备注，分页；点开再取 `spec`。
- 技能：列表只返回最新版摘要，版本和文件清单放到详情接口。
- 代码仓库：对方接口支持时按页取，或缓存用户目录。
- 通知：改游标分页。
- 岗位、模型、知识集：确认数量级；确实少就补上理由，否则分页。

**成本**：中。逐个接口改，回归对应页面。
