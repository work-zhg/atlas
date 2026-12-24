# 15 · 同一套业务规则在前后端各实现一遍（已修）

> **已修**：公式解析、流程依赖推导各建一份共用的 JSON 用例（report/testdata/expr-cases.json、teamflow/testdata/flow-cases.json），前后端测试都跑；表单字段类型、规则类型、团队动作要的操作码和级别也放在里面。沙箱权限、机密变量名、入口地址、图表工具名由 scripts/tests/test_mirrored_constants.py 直接比对。比对时修了三处不一致：全角数字后端认前端不认；报错里的运算符写法；并行组删到只剩一条多节点轨道时前端没有拆成顺序步骤。前端没用到的「是不是比率」判断删掉了。

**级别**：P3

## 位置

- `teamflow/web/src/lib/structure.ts:2`
- `teamflow/web/src/lib/form.ts:2`
- `report/web/src/lib/expr.ts:2`
- `agent-platform/web/src/features/credentials/kinds.ts:18`
- `agent-platform/web/src/features/files/renderers.tsx:26`
- `usercenter/web/src/lib/format.ts:25`

## 现状

流程依赖推导、表单默认属性、指标公式解析、机密变量名规则、HTML 预览的沙箱权限、应用入口地址规则都有前后端两份，靠注释提醒同步。比对了流程依赖推导、表单类型和默认属性、机密变量名、沙箱权限和入口地址：没有发现影响结果的差异。公式解析没有逐条比对。

## 影响

前端为了即时反馈需要本地判断，保存时又以服务端为准，所以是合理取舍。风险在于以后只改一边。其中沙箱权限是安全设置，漂移的后果最重。

## 建议

不必合并实现。给公式解析、流程依赖推导建一份共用的 JSON 用例，前后端测试都跑；沙箱权限、正则这类常量用测试直接比对。

**成本**：小。只加测试。
