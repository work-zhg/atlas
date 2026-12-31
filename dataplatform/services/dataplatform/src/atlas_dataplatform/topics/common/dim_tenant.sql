/*
title: 企业（每天一份）
description: 每家企业当天叫什么名字、哪一天开通的。
layer: dim
snapshot: true
primary_key: [biz_date, tenant_uuid]
columns:
  - tenant_uuid | VARCHAR(36) | 企业编号
  - biz_date    | DATE        | 业务日期
  - tenant_name | STRING      | 企业
  - opened_at   | DATETIME    | 开通时间，世界标准时间
*/
SELECT t.tenant_uuid, t.biz_date, t.tenant_name, t.opened_at
FROM ods_tenant AS t
WHERE t.biz_date = :biz_date
