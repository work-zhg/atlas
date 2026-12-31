/*
title: 模型用量日汇总
description: 企业 × 日期 × 部门 × 人 × 智能体 × 模型，一张汇总管所有看法。不存比率，存分子和分母：成功率 = 成功次数 ÷ 调用次数，平均耗时 = 总耗时 ÷ 调用次数，由报表相除。
layer: dws
view:
  kind: tenant
  every: minutes
  about: 每天按模型、部门、人员、智能体合计 | Daily totals by model, department, person, and agent
primary_key: [tenant_uuid, biz_date, model, dept_uuid, user_uuid, agent_uuid]
totals:
  call_count: {table: ods_model_call}
  cost: {table: ods_model_call, column: cost}
  input_tokens: {table: ods_model_call, column: input_tokens}
  output_tokens: {table: ods_model_call, column: output_tokens}
columns:
  - tenant_uuid        | VARCHAR(36)   | 企业编号               | Organization ID
  - biz_date           | DATE          | 业务日期               | Date
  - model              | STRING        | 模型                   | Model
  - dept_uuid          | STRING        | 部门编号               | Department ID
  - dept_name          | STRING        | 部门                   | Department
  - user_uuid          | STRING        | 人员编号               | Person ID
  - user_name          | STRING        | 姓名                   | Name
  - agent_uuid         | STRING        | 智能体编号             | Agent ID
  - agent_name         | STRING        | 智能体                 | Agent
  - call_count         | BIGINT        | 调用次数（次）         | Calls (calls)
  - success_count      | BIGINT        | 成功次数（次）         | Successful calls (calls)
  - input_tokens       | BIGINT        | 输入 token（个）       | Input tokens (tokens)
  - cache_hit_tokens   | BIGINT        | 命中缓存的 token（个） | Cached input tokens (tokens)
  - cache_write_tokens | BIGINT        | 写入缓存的 token（个） | Cache write tokens (tokens)
  - output_tokens      | BIGINT        | 输出 token（个）       | Output tokens (tokens)
  - duration_ms        | BIGINT        | 总耗时（毫秒）         | Total duration (ms)
  - cost               | DECIMAL(38,6) | 费用（元）             | Cost (CNY)
*/
SELECT
  c.tenant_uuid,
  c.biz_date,
  c.model,
  c.dept_uuid,
  MAX(c.dept_name) AS dept_name,
  c.user_uuid,
  MAX(c.user_name) AS user_name,
  c.agent_uuid,
  MAX(c.agent_name) AS agent_name,
  SUM(c.call_count) AS call_count,
  SUM(c.success_count) AS success_count,
  SUM(c.input_tokens) AS input_tokens,
  SUM(c.cache_hit_tokens) AS cache_hit_tokens,
  SUM(c.cache_write_tokens) AS cache_write_tokens,
  SUM(c.output_tokens) AS output_tokens,
  SUM(c.duration_ms) AS duration_ms,
  SUM(c.cost) AS cost
FROM dwd_model_call AS c
WHERE c.biz_date = :biz_date
GROUP BY c.tenant_uuid, c.biz_date, c.model, c.dept_uuid, c.user_uuid, c.agent_uuid
