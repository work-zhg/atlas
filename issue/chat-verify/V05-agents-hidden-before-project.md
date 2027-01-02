# V05 · 新项目建好之前，查不到有哪些数字员工可以选

**级别**：P3

## 位置

- `teamflow/services/teamflow/src/atlas_teamflow/outline/search.py:23`
- `teamflow/services/teamflow/src/atlas_teamflow/outline/projects.py:132`
- `teamflow/skill/package/SKILL.md:64`

## 现状

可选的成员和数字员工只有 `teamflow_read_project` 会返回，而它要求项目已经存在。`teamflow_find` 返回的团队信息里没有这两项。

用户要配到一个新项目时，智能体先读新项目，失败；再去读同一个团队里的另一个项目，借它的名单来用。

## 影响

多两次调用。团队里一个项目都没有时，没有别的项目可借，智能体只能先建空项目，或者让用户自己报名字。后一种情况是读代码得出的，没有实测。

## 建议

`teamflow_read_project` 允许只写团队，返回这个团队的成员、数字员工和已经发布的模板；登记文件和技能跟着改。

**成本**：中。改接口、登记文件、技能和它们的测试。
