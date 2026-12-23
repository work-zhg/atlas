"""server 自己的领域词汇。

workspace_layout  工作区在对象存储里的布局（按人、按会话）
model_builder     造模型的接缝：服务层和执行器共用
run_executor      「让这个 run 跑起来」的协议：服务层只依赖它，执行器来实现

★ run 的配置词汇（AgentSpec）、事件流契约（TraceEvent）、存储格式的消息在
  atlas_engine.contracts；内置工具目录、消息互转在 atlas_engine.runtime —— 它们是
  原生运行时与 server 之间的契约，2026-11-07 随方案 3 搬进 engine。
"""
