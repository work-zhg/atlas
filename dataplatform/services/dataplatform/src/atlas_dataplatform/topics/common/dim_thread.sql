/*
title: 见过的会话
description: 会话是谁建的。每天把见过的会话都留下来：用户以后删了会话，过去的费用仍然算得到人。
layer: dim
whole_table_by: first_seen_on
primary_key: [thread_uuid]
columns:
  - tenant_uuid     | VARCHAR(36) | 企业编号
  - thread_uuid     | VARCHAR(36) | 会话编号
  - created_by_uuid | VARCHAR(36) | 建会话的人
  - first_seen_on   | DATE        | 第一次见到
  - last_seen_on    | DATE        | 最近一次见到
*/
SELECT
  s.tenant_uuid,
  s.thread_uuid,
  MAX_BY(s.created_by_uuid, s.last_seen_on) AS created_by_uuid,
  MIN(s.first_seen_on) AS first_seen_on,
  MAX(s.last_seen_on) AS last_seen_on
FROM (
  SELECT t.tenant_uuid, t.thread_uuid, t.created_by_uuid,
         t.biz_date AS first_seen_on, t.biz_date AS last_seen_on
  FROM ods_thread AS t
  WHERE t.biz_date = :biz_date
  UNION ALL
  SELECT p.tenant_uuid, p.thread_uuid, p.created_by_uuid, p.first_seen_on, p.last_seen_on
  FROM dim_thread AS p
) AS s
GROUP BY s.tenant_uuid, s.thread_uuid
