# D15 · 其他表的列有零散出入（已修）

> **已修**：170 张表的列、类型、可空、索引全部按代码改好；scripts/check_c4.py 进 CI，以后对不上会报红

**严重程度**：低　**类型**：文档过期

## 位置

- `c4-model/agent/credentials/code-credentials-store.html:495`
- `c4-model/opscenter/code-tenants.html:129`
- `opscenter/services/opscenter/src/atlas_opscenter/db/models.py:98`

## 不一致的地方

- 凭据的 4 张表：图上列名是 `owner_uid`，代码是 `owner_uuid`。
- 运营操作：图上用 `version` 做版本号比对，代码用租约 `lease_owner`、`lease_until`。
- `sandbox_account`：图上叫 `subject`，代码是 `user_uuid`。
- 图上缺少的列：`gw_route.param_style`、`gw_market_model.param_style` 与 `first_content_timeout_s`、`sandbox_instance` 的两个 KMS 列、`kb_document.file_size`、`thread.latest_state` 与 `model`，以及 TeamFlow 多张表的 `created_by`、`note` 等。

## 影响

查库时会对不上列名。多数是后来新增、图没跟上。

## 建议

下次改到对应模块时一起更新；`owner_uuid` 和租约两处建议先改。
