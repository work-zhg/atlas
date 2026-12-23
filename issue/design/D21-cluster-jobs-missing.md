# D21 · 定时任务库只做了「实例任务」，「集群任务」没有实现

**严重程度**：中　**类型**：目标未实现（功能）

**状态**：已记录，以后做（2026-12-23 决定）。

## 位置

- `c4-model/infra-platform/code-jobs.html:221`
- `c4-model/infra-platform/code-jobs.html:339`
- `c4-model/infra-platform/code-jobs.html:80`
- `infra-platform/libs/jobs/src/atlas_jobs/registry.py:25`
- `infra-platform/libs/jobs/src/atlas_jobs/routes.py:90`

## 目标和现状

目标是两种任务：实例任务（每个进程各跑一份）和集群任务（定义存库、全集群同一时刻只跑一份，类似 Quartz），而且集群任务是默认的。

代码里只有实例任务，注释写明「集群任务还没实现」。图上缺这些：
- 类：`ClusterRunner`、`JobExecutor`、`JobRepository`、`JobDefinition`、`Trigger`、`JobRun`、`JobSettings`
- 表：`app_job`、`app_job_run`
- 接口：建、改、删任务定义，立即触发、暂停、恢复，执行历史；现在只有一个 `GET /jobs`

## 影响

- 运维不能在界面上暂停、立即执行某个任务，也查不到执行历史，只有各实例最近一次的情况。
- 改执行周期要靠配置或发版。
- 需要全集群只跑一份的任务，只能各自实现互斥（例如 Agent 服务的 `maintainer.py` 自己用 Redis 选主）。

## 建议

先确认还要不要。要做就按图补上；不做就把图改成只有实例任务，并把集群任务移到「以后」。图上目前没有任何地方说明这一半没做。
