# D19 · 管理员给个人 Key 设的月预算，员工自己就能改掉（已修）

> **已修**：个人 Key 单独存一份管理员上限（月预算、每分钟请求数、有效期），本人只能在上限以内改，不填就跟着上限走。上限只管这一把 Key，持有人还能再建别的：要按人管总额得另做。

**严重程度**：中　**类型**：设计不合理

## 位置

- `agent-platform/services/modelgateway/src/atlas_modelgateway/api/admin.py:601`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/api/admin.py:701`
- `agent-platform/doc/design/model-gateway-design.html:755`

## 设计和现状

管理员和员工改的是同一组字段（月预算、每分钟请求数、有效期）。员工调 `PUT /api/v1/keys/me/{id}` 可以调高或清空管理员设的值，没有校验。

原设计用「管理员硬上限」防这件事，但只覆盖 5 小时 / 24 小时额度，月预算从来没有保护。这次按决定去掉了滚动额度，硬上限也随之删掉了。

## 影响

管理员以为控制住了个人费用，实际控制不住。修改有审计记录，但不会拦。

## 建议

只为现有三个字段保存一份管理员上限，员工只能在上限以内改；不用做滚动额度。如果本来就打算让员工自己管，就在管理页上写明「本人可以修改」。
