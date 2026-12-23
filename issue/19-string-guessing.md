# 19 · 几处靠字符串内容推断含义

**级别**：P3

## 位置

- `report/services/report/src/atlas_report/datasets/service.py:446`
- `opscenter/services/opscenter/src/atlas_opscenter/access.py:107`
- `usercenter/services/usercenter/src/atlas_usercenter/builtin.py:75`

## 现状

- 报表按表名后缀（`_d`、`_day`、`_daily`）猜日汇总，其余一律按月。
- 运营中心按路径是否以 `/tenants` 开头，决定请求属于哪个权限模块。
- 用户中心按操作码冒号前的部分挑选内置角色权限，而操作登记表里本来就有 `module` 字段。

## 影响

- 按日的明细表若不带这些后缀，会被当成按月，用户没注意时图表粒度会错。
- 新增路径或操作码时，权限可能归错模块。

## 建议

- 报表：建数据集时让用户确认粒度，猜测只作预选；或按时间字段的实际数据推断。
- 运营中心：在代理规则里显式标注所属模块。
- 用户中心：直接用登记表的 `module` 字段筛选。

**成本**：小。分别回归建数据集、运营权限、内置角色。
