# V14 · 按分钟更新的数据，表格写了只取 30 行也不起作用

**级别**：P3

## 位置

- `report/services/report/src/atlas_report/query/service.py:132`
- `deploy/server/mcp-report-dashboards.yaml:91`

## 现状

按分钟更新的数据集，图里有时间时，`limit` 会换成系统上限。这样折线不会被截断，但表格也一样处理。

实测：服务器看板的「采样明细」写了 `limit: 30`，智能体说是「最近 30 条」，页面上是共 121 条。

## 影响

智能体说的和页面上看到的不一样。

## 建议

表格照 `limit` 取；别的图形换掉 `limit` 时，在返回里说明没有用上。

**成本**：小。
