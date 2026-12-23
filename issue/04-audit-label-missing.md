# 04 · 运营审计缺少「自助注册设置」的名称和分类

**级别**：P1

## 位置

- `opscenter/services/opscenter/src/atlas_opscenter/signup.py:529`
- `opscenter/web/src/app/(console)/audit/page.tsx:30`
- `opscenter/web/src/app/(console)/audit/page.tsx:24`

## 现状

后端修改自助注册设置时写入动作 `signup.settings`。前端的动作名称表里没有它，分类筛选也只有 `tenant.` 和 `system.`。

## 影响

审计列表的「操作」直接显示英文编码 `signup.settings`，也没有对应的分类可筛。后端每加一种动作都会重演。

## 建议

先补上 `signup.settings` 和「自助注册」分类。长期由后端登记动作的编码、名称和分类，审计接口返回 `action_label` 与分类列表，前端不再维护。

**成本**：小。回归审计页的显示和筛选。
