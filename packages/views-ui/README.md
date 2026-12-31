# @atlas/views-ui

监控告警和报表平台共用的「数据视图」两页和查询编辑器。两边的后端用同样的路径、同样的字段（`/v1/views…`、`/v1/metrics`），类型取自 `@atlas/api-types/monitoring`。

| 导出 | 用在哪 |
|---|---|
| `ViewsPage`、`ViewPage` | 数据视图的列表和一张视图（数据、字段）。用视图做什么由应用传：监控告警是「新建规则」，报表平台是「新建数据集」 |
| `Workbench`、`ViewFields`、`MetricFields`、`FieldList` | 查询编辑区：左边是字段或指标，点一下插进查询 |
| `QueryEditor`、`QueryText` | 写 SQL、PromQL 的编辑器，和只读的样子。`ref.insert(文字)` 插到光标处，⌘/Ctrl+Enter 运行 |
| `ResultPane`、`QueryResult` | 查询结果：几行、几秒、数据截至什么时候，实际执行的语句，哪一行写错了 |
| `useViews`、`useMetrics` | 取有哪些视图、哪些指标，第一个参数是应用自己的接口前缀 |
| `cellText`、`numberText` | 单元格和数字怎么显示 |

编辑器是一个透明的输入框盖在上了色的文字上面，两层的字体、行高、换行必须一样，改样式时两层一起改（`query.module.css`）。没有用 Monaco：它有几兆，这里只要上色和行号。

用法：应用的 `package.json` 加 `@atlas/views-ui`，`next.config.mjs` 的 `packages` 里也加上。
