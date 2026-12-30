/*
title: 模型用量日汇总
description: 企业 × 日期 × 部门 × 人 × 智能体 × 模型，一张汇总管所有看法。不存比率，存分子和分母：成功率 = 成功次数 ÷ 调用次数，平均耗时 = 总耗时 ÷ 调用次数，由报表相除。
layer: dws
publish: true
primary_key: [tenant_uuid, biz_date, model, dept_uuid, user_uuid, agent_uuid]
totals:
  call_count: {table: ods_model_call}
  cost: {table: ods_model_call, column: cost}
  input_tokens: {table: ods_model_call, column: input_tokens}
  output_tokens: {table: ods_model_call, column: output_tokens}
alerts:
  metrics:
    model_cost: {category: cost, add: [cost], digits: 2, gap: {dimension: model, happened: [call_count], link: /atlas-ui/models}}
    model_calls: {category: calls, add: [call_count]}
    model_failures: {category: calls, add: [call_count], subtract: [success_count], per: [call_count], times: 100, digits: 1}
    model_latency: {category: calls, add: [duration_ms], per: [call_count], times: 0.001, digits: 1}
    model_tokens: {category: calls, add: [input_tokens, output_tokens], times: 0.0001, digits: 1}
  dimensions:
    model: {id: model, name: model}
    dept: {id: dept_uuid, name: dept_name}
    user: {id: user_uuid, name: user_name}
    agent: {id: agent_uuid, name: agent_name}
columns:
  - tenant_uuid        | VARCHAR(36)   | 企业编号
  - biz_date           | DATE          | 业务日期
  - model              | STRING        | 模型
  - dept_uuid          | STRING        | 部门编号
  - dept_name          | STRING        | 部门
  - user_uuid          | STRING        | 人员编号
  - user_name          | STRING        | 姓名
  - agent_uuid         | STRING        | 智能体编号
  - agent_name         | STRING        | 智能体
  - call_count         | BIGINT        | 调用次数（次）
  - success_count      | BIGINT        | 成功次数（次）
  - input_tokens       | BIGINT        | 输入 token（个）
  - cache_hit_tokens   | BIGINT        | 命中缓存的 token（个）
  - cache_write_tokens | BIGINT        | 写入缓存的 token（个）
  - output_tokens      | BIGINT        | 输出 token（个）
  - duration_ms        | BIGINT        | 总耗时（毫秒）
  - cost               | DECIMAL(38,6) | 费用（元）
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
