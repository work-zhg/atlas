/*
title: 模型调用明细
description: 一次调用一行，补上是谁、哪个部门、哪个智能体。查不到的写「未知」，知识库检索、向量化这类系统自己发起的写「系统功能」，这些行照样留着，总数才对得上。
layer: dwd
publish: true
retention_months: 25
primary_key: [call_uuid]
totals:
  call_count: {table: ods_model_call}
  cost: {table: ods_model_call, column: cost}
  input_tokens: {table: ods_model_call, column: input_tokens}
  output_tokens: {table: ods_model_call, column: output_tokens}
columns:
  - tenant_uuid        | VARCHAR(36)   | 企业编号
  - biz_date           | DATE          | 业务日期
  - call_uuid          | VARCHAR(36)   | 调用编号
  - started_at         | DATETIME      | 开始时间，世界标准时间
  - model              | STRING        | 模型
  - agent_uuid         | STRING        | 智能体编号
  - agent_name         | STRING        | 智能体
  - user_uuid          | STRING        | 人员编号
  - user_name          | STRING        | 姓名
  - dept_uuid          | STRING        | 部门编号
  - dept_name          | STRING        | 部门
  - thread_uuid        | STRING        | 会话编号
  - status             | STRING        | 结果
  - error_category     | STRING        | 失败原因代码
  - error_name         | STRING        | 失败原因
  - call_count         | BIGINT        | 调用次数（次）
  - success_count      | BIGINT        | 成功次数（次）
  - input_tokens       | BIGINT        | 输入 token（个）
  - cache_hit_tokens   | BIGINT        | 命中缓存的 token（个）
  - cache_write_tokens | BIGINT        | 写入缓存的 token（个）
  - output_tokens      | BIGINT        | 输出 token（个）
  - first_content_ms   | BIGINT        | 首字耗时（毫秒）
  - duration_ms        | BIGINT        | 总耗时（毫秒）
  - cost               | DECIMAL(38,6) | 费用（元）
*/
SELECT
  c.tenant_uuid,
  c.biz_date,
  c.call_uuid,
  c.started_at,
  c.model,
  CASE WHEN k.client_type = 'Service' THEN 'system' ELSE COALESCE(a.agent_uuid, 'unknown') END AS agent_uuid,
  CASE WHEN k.client_type = 'Service' THEN '系统功能' ELSE COALESCE(a.agent_name, '未知') END AS agent_name,
  CASE WHEN u.user_uuid IS NOT NULL THEN u.user_uuid
       WHEN k.client_type = 'Service' THEN 'system' ELSE 'unknown' END AS user_uuid,
  CASE WHEN u.user_uuid IS NOT NULL THEN u.user_name
       WHEN k.client_type = 'Service' THEN '系统功能' ELSE '未知' END AS user_name,
  CASE WHEN u.user_uuid IS NOT NULL THEN COALESCE(u.dept_uuid, 'none')
       WHEN k.client_type = 'Service' THEN 'system' ELSE 'unknown' END AS dept_uuid,
  CASE WHEN u.user_uuid IS NOT NULL THEN COALESCE(u.dept_name, '没有部门')
       WHEN k.client_type = 'Service' THEN '系统功能' ELSE '未知' END AS dept_name,
  c.session_key AS thread_uuid,
  c.status,
  c.error_category,
  c.error_name,
  1 AS call_count,
  IF(c.status = 'ok', 1, 0) AS success_count,
  c.input_tokens,
  c.cache_hit_tokens,
  c.cache_write_tokens,
  c.output_tokens,
  c.first_content_ms,
  c.duration_ms,
  c.cost
FROM ods_model_call AS c
LEFT JOIN ods_api_key AS k
  ON k.tenant_uuid = c.tenant_uuid AND k.biz_date = c.biz_date AND k.key_uuid = c.key_uuid
LEFT JOIN dim_agent AS a
  ON a.tenant_uuid = c.tenant_uuid AND a.biz_date = c.biz_date AND a.agent_uuid = k.client_code
LEFT JOIN dim_thread AS t
  ON t.tenant_uuid = c.tenant_uuid AND t.thread_uuid = c.session_key
LEFT JOIN dim_user AS u
  ON u.tenant_uuid = c.tenant_uuid AND u.biz_date = c.biz_date
  AND u.user_uuid = COALESCE(t.created_by_uuid, k.user_uuid)
WHERE c.biz_date = :biz_date
