/*
title: 人员（每天一份）
description: 每个人当天在哪个部门。用当天的快照，不用今天的：后来调了部门，过去的费用仍算原部门的。
layer: dim
snapshot: true
primary_key: [biz_date, user_uuid]
columns:
  - tenant_uuid | VARCHAR(36) | 企业编号
  - biz_date    | DATE        | 业务日期
  - user_uuid   | VARCHAR(36) | 人员编号
  - user_name   | STRING      | 姓名
  - user_type   | STRING      | 人员类型
  - dept_uuid   | VARCHAR(36) | 部门编号
  - dept_name   | STRING      | 部门
*/
SELECT
  u.tenant_uuid,
  u.biz_date,
  u.user_uuid,
  u.user_name,
  u.user_type,
  u.dept_uuid,
  d.dept_name
FROM ods_user AS u
LEFT JOIN ods_dept AS d
  ON d.tenant_uuid = u.tenant_uuid AND d.biz_date = u.biz_date AND d.dept_uuid = u.dept_uuid
WHERE u.biz_date = :biz_date
