/*
title: 各企业用量日汇总
description: 企业 × 日期 × 模型，只有合计，没有人和部门。关闭了的企业并在「已关闭的企业」里，总数不变。
layer: dws
view:
  kind: platform
  every: minutes
  about: 每天按企业、模型合计 | Daily totals by organization and model
primary_key: [tenant_uuid, biz_date, model]
totals:
  call_count: {table: dws_model_usage_day, column: call_count, by: tenant_uuid}
  success_count: {table: dws_model_usage_day, column: success_count, by: tenant_uuid}
  input_tokens: {table: dws_model_usage_day, column: input_tokens, by: tenant_uuid}
  cache_hit_tokens: {table: dws_model_usage_day, column: cache_hit_tokens, by: tenant_uuid}
  cache_write_tokens: {table: dws_model_usage_day, column: cache_write_tokens, by: tenant_uuid}
  output_tokens: {table: dws_model_usage_day, column: output_tokens, by: tenant_uuid}
  duration_ms: {table: dws_model_usage_day, column: duration_ms, by: tenant_uuid}
  cost: {table: dws_model_usage_day, column: cost, by: tenant_uuid}
columns:
  - tenant_uuid        | VARCHAR(36)   | 企业编号               | Organization ID
  - tenant_name        | STRING        | 企业                   | Organization
  - biz_date           | DATE          | 业务日期               | Date
  - model              | STRING        | 模型                   | Model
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
  s.tenant_uuid,
  MAX(s.tenant_name) AS tenant_name,
  s.biz_date,
  s.model,
  SUM(s.call_count) AS call_count,
  SUM(s.success_count) AS success_count,
  SUM(s.input_tokens) AS input_tokens,
  SUM(s.cache_hit_tokens) AS cache_hit_tokens,
  SUM(s.cache_write_tokens) AS cache_write_tokens,
  SUM(s.output_tokens) AS output_tokens,
  SUM(s.duration_ms) AS duration_ms,
  SUM(s.cost) AS cost
FROM (
  SELECT u.tenant_uuid, COALESCE(t.tenant_name, '未知') AS tenant_name, u.biz_date, u.model,
         u.call_count, u.success_count, u.input_tokens, u.cache_hit_tokens, u.cache_write_tokens,
         u.output_tokens, u.duration_ms, u.cost
  FROM dws_model_usage_day AS u
  LEFT JOIN dim_tenant AS t
    ON t.tenant_uuid = u.tenant_uuid AND t.biz_date = u.biz_date
  WHERE u.biz_date = :biz_date
  UNION ALL
  SELECT c.tenant_uuid, c.tenant_name, c.biz_date, c.model,
         c.call_count, c.success_count, c.input_tokens, c.cache_hit_tokens, c.cache_write_tokens,
         c.output_tokens, c.duration_ms, c.cost
  FROM dws_tenant_usage_day AS c
  WHERE c.biz_date = :biz_date AND c.tenant_uuid = '00000000-0000-0000-0000-000000000000'
) AS s
GROUP BY s.tenant_uuid, s.biz_date, s.model
