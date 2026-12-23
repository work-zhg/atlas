/*
title: 智能体（每天一份）
description: 每个智能体当天叫什么名字。
layer: dim
snapshot: true
primary_key: [biz_date, agent_uuid]
columns:
  - tenant_uuid | VARCHAR(36) | 企业编号
  - biz_date    | DATE        | 业务日期
  - agent_uuid  | VARCHAR(36) | 智能体编号
  - agent_name  | STRING      | 智能体
*/
SELECT a.tenant_uuid, a.biz_date, a.agent_uuid, a.agent_name
FROM ods_agent AS a
WHERE a.biz_date = :biz_date
