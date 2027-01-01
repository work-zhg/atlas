from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atlas_appconfig import code_default, param
from atlas_servicekit import ServiceSettings, repo_root
from pydantic import AfterValidator, Field, SecretStr, field_validator

from .i18n import t


def _known_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(t("param.unknownTimezone", value=value)) from exc
    return value


class Settings(ServiceSettings):
    config_name = "agent"

    http_port: int = 8000

    database_url: str
    #: 本进程的数据库连接池：常驻 db_pool_size 个，忙时再多开 db_max_overflow 个；
    #: 都占满时新请求最多等 db_pool_timeout_s，等不到回 503（main.py）。
    #: ★ 跑着的 run 只在读写时短暂借连接，不常占；跟着 run.max_concurrent 调的是峰值时
    #:   同时开跑、写检查点的量。各服务的池加起来要小于 PostgreSQL 的 max_connections
    #:   （deploy/server/10-infra.yaml：300）
    db_pool_size: int = 20
    db_max_overflow: int = 20
    db_pool_timeout_s: float = 30.0
    redis_url: str
    #: 按用途拆到别的 Redis 实例（redisx.py）；不配就和 redis_url 同一个实例。
    #:   events   会话事件流、序号、取消标记、会话锁、幂等键：写入最多、占内存最多
    #:   notices  跨副本通知（发布 / 订阅，不存数据）
    #: ★ 所有副本要一起切：切换期间两边副本看不到对方的事件和取消（docs 见 redisx.py）
    redis_events_url: str | None = None
    redis_notices_url: str | None = None
    #: 共享连接池（redisx.RedisComponent）里短命令那个池的连接上限，和用满时等空出连接的上限
    redis_max_connections: int = 100
    redis_pool_timeout_s: float = 10.0

    #: 运营接口（/ops/v1，c4-model/agent/code-ops.html）的签名密钥，和运营中心里登记 Atlas 时的
    #: 一致。空 = 运营接口没启用（一律 403）：租户配额、沙箱模板、系统参数都改不了
    ops_api_key: SecretStr | None = None

    #: 进程角色：api 只接请求与 SSE（并发上限为 0，它接到的 run 由别的实例的兜底任务接走）；
    #: runner 只执行 run；all 两者都做（小规模部署 / 本机开发）。按 Deployment 分，所以是部署配置
    server_role: Literal["api", "runner", "all"] = "all"
    #: 实例 id（run 租约的 owner）。空 = 启动时按 主机名-pid-随机串 生成。
    #: ★ 必须每个进程不同：同名的两个实例会互相续对方的租约。
    instance_id: str = ""

    #: 沙箱服务（OpenSandbox 的 lifecycle server）的访问密钥
    opensandbox_sbx_api_key: SecretStr = SecretStr("")
    opensandbox_bench_api_key: SecretStr = SecretStr("")
    opensandbox_cli_api_key: SecretStr = SecretStr("")
    #: lifecycle server 所在的命名空间：发布沙箱模板时写那里的 ConfigMap、滚动重启那里的 Deployment
    opensandbox_namespace: str = "opensandbox-system"
    #: 整桶的静态 PVC（运维预建，写穿式 S3 CSI）。每个沙箱按 subPath 把这个人的整个前缀挂到 /data
    sandbox_pvc: str = "atlas-oss"
    #: 评测档沙箱的出网代理（http://用户:口令@主机:端口）。★ 只注入评测档：题目按「能上网」设计
    #:   （校验时还要从 GitHub 装 uv），而部署环境未必直连得了。空 = 不设代理
    sandbox_bench_proxy: SecretStr = SecretStr("")

    #: 沙箱浏览器的登录态加密密钥：{版本: base64 编码的 32 字节}（JSON，来自 Secret）。最大的版本
    #: 用来加密，旧版本只用来解密 —— 换钥匙时加一个新版本、旧的留着。空 = 这个部署不能开浏览器
    browser_state_keys: dict[int, SecretStr] = Field(default_factory=dict)
    #: 画面口令的派生密钥：口令 = HMAC(它, sandbox_uuid)。不存，转发画面时任何实例都能再算出来
    browser_view_secret: SecretStr = SecretStr("")

    #: 身份凭据（X-Identity-Grant）的签名密钥，与 MCP 网关的 ATLAS_MCPGW_IDENTITY_GRANT_SECRET
    #: 一致。
    #: 智能体经网关调服务时带上它，网关验签后给上游写这一轮的 auth-uid。空 = 不签：上游只看得到
    #: 智能体 Key 的主体，按数字员工核对的（TeamFlow 改表单）会拒绝
    mcp_identity_grant_secret: SecretStr | None = None
    #: 调设备网关内部接口、接本机会话的服务令牌（与网关的 ATLAS_DEVICEGW_INTERNAL_TOKEN 一致）
    device_gateway_token: SecretStr | None = None

    oss_endpoint: str | None = None
    oss_bucket: str | None = None
    #: 桶内的环境前缀。多环境共用一个桶时靠它隔离。
    oss_root: str = "atlas"
    oss_access_key_id: SecretStr | None = None
    oss_access_key_secret: SecretStr | None = None
    #: MinIO 等自建服务常用 path-style；阿里云 OSS / AWS 用 virtual-hosted。
    oss_addressing_style: Literal["auto", "path", "virtual"] = "auto"
    oss_region: str = "us-east-1"

    #: 技能版本内容的磁盘缓存（容器里的目录）。进程重启不该让全部会话重新拉配置。
    skill_cache_dir: Path = (repo_root() or Path("/tmp")) / "var" / "cache" / "skill"

    otel_enabled: bool = False
    #: OTLP over HTTP 的基地址（Collector 的 4318）。
    otel_endpoint: str = "http://127.0.0.1:4318"
    otel_service_name: str = "atlas-server"
    #: 内容采集档位（langfuse-integration-design §9）：off 只有元数据；io 再加 trace 的输入输出与
    #: 工具参数和结果预览；full 再加每次模型调用的完整输入输出。★ 默认 off，开启前要确认合规
    #: （内容里有用户的私有代码、密钥、内部文档）。兼容旧配置：true → full，false → off。
    otel_capture_content: Literal["off", "io", "full"] = "off"
    #: 单个内容字段的上限（字符）。超出截断并标注，防止一条 span 撑爆后端。
    otel_content_max_chars: int = 32_768
    #: 遥测环境名（local / test / prod），写进 trace，让不同环境的数据分开。None = 不写。
    otel_environment: str | None = None

    @field_validator("otel_capture_content", mode="before")
    @classmethod
    def _content_level_compat(cls, value: object) -> object:
        if isinstance(value, bool):
            return "full" if value else "off"
        if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0"):
            return "full" if value.strip().lower() in ("true", "1") else "off"
        return value

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    #: 预览站点的对外地址（不含路径）。None = 与 API 同址。
    #: ★ 生产建议配独立域名：同址时隔离完全依赖 CSP sandbox 头（doc/detail/file-preview.html §07）。
    preview_base_url: str | None = None

    sandbox_quota_per_user: int = code_default(10)
    sandbox_image_allow_prefixes: list[str] = code_default([])
    sandbox_bench_image_allow_prefixes: list[str] = code_default([])
    workspace_upload_max_mb: int = code_default(10)
    workspace_quota_mb: int = code_default(0)
    device_preview_max_mb: int = code_default(20)
    device_download_max_mb: int = code_default(200)
    browser_sandbox_image: str = code_default("")
    browser_cli_image: str = code_default("")
    browser_skill: str = code_default("")
    browser_computer_use_skill: str = code_default("")

    model_timeout_s: float = param(
        120.0,
        name="model.timeout_s",
        description=t("param.modelTimeout"),
        gt=0,
    )
    model_platform_url: str = param(
        "http://127.0.0.1:8090",
        name="model.platform_url",
        description=t("param.modelPlatformUrl"),
        restart=True,
    )
    model_gateway_url: str = param(
        "http://127.0.0.1:8091/universal",
        name="model.gateway_url",
        description=(t("param.modelGatewayUrl")),
    )
    model_platform_timeout_s: float = param(
        10.0, name="model.platform_timeout_s", description=t("param.modelPlatformTimeout"), gt=0
    )

    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        description=t("param.ucUrl"),
        restart=True,
    )
    uc_app_code: str = param(
        "atlas",
        name="uc.app_code",
        description=(t("param.ucAppCode")),
        restart=True,
    )
    authz_snapshot_ttl_s: float = param(
        300.0,
        name="uc.authz_ttl_s",
        description=t("param.authzCache"),
        ge=0,
    )
    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        description=t("param.kmsUrl"),
        restart=True,
    )
    kms_rewrap_interval_s: float = param(
        86_400.0,
        name="kms.rewrap_interval_s",
        description=t("param.kmsRewrap"),
        ge=0,
        restart=True,
    )

    prompt_timezone: Annotated[str, AfterValidator(_known_timezone)] = param(
        "Asia/Shanghai",
        name="prompt.timezone",
        description=t("param.timezone"),
    )
    prompt_cache_ttl: Literal["5m", "1h"] = param(
        "5m",
        name="prompt.cache_ttl",
        description=(t("param.cacheTtl")),
    )
    context_result_limit_tokens: int = param(
        32_000,
        name="context.result_limit_tokens",
        description=t("param.resultLimit"),
        ge=1_000,
    )
    context_batch_cap_tokens: int = param(
        80_000,
        name="context.batch_cap_tokens",
        description=t("param.resultsLimit"),
        ge=1_000,
    )
    context_window_fallback: int = param(
        128_000,
        name="context.window_fallback",
        description=t("param.windowFallback"),
        ge=8_000,
    )
    fixed_skills_max: int = param(
        10, name="select.fixed_skills_max", description=t("param.fixedSkillsMax"), ge=1
    )
    fixed_tools_max: int = param(
        30, name="select.fixed_tools_max", description=t("param.fixedToolsMax"), ge=1
    )
    fixed_tokens_max: int = param(
        20_000, name="select.fixed_tokens_max", description=t("param.fixedTokensMax"), ge=1_000
    )
    select_over_skills: int = param(
        20, name="select.over_skills", description=t("param.selectOverSkills"), ge=0
    )
    select_over_tools: int = param(
        30, name="select.over_tools", description=t("param.selectOverTools"), ge=0
    )
    select_over_tokens: int = param(
        20_000, name="select.over_tokens", description=t("param.selectOverTokens"), ge=0
    )
    select_timeout_s: float = param(
        3.0, name="select.timeout_s", description=t("param.selectTimeout"), gt=0
    )
    titling_timeout_s: float = param(
        15.0, name="title.timeout_s", description=t("param.titleTimeout"), gt=0
    )
    approval_judge_timeout_s: float = param(
        60.0,
        name="judge.timeout_s",
        description=t("param.judgeTimeout"),
        gt=0,
    )

    max_concurrent_runs: int = param(
        32,
        name="run.max_concurrent",
        description=(t("param.runsPerInstance")),
        ge=0,
    )
    run_lease_s: float = param(
        30.0,
        name="run.lease_s",
        description=(t("param.runLease")),
        gt=0,
        restart=True,
    )
    run_recovery_interval_s: float = param(
        10.0,
        name="run.recovery_interval_s",
        description=(t("param.recoveryInterval")),
        gt=0,
        restart=True,
    )
    run_recovery_queued_s: float = param(
        5.0,
        name="run.recovery_queued_s",
        description=t("param.queuedFor"),
        ge=0,
    )
    drain_timeout_s: float = param(
        60.0,
        name="run.drain_timeout_s",
        description=(t("param.drainTimeout")),
        gt=0,
    )
    run_events_ttl_s: int = param(
        86_400,
        name="run.events_ttl_s",
        description=t("param.eventsTtl"),
        ge=60,
        restart=True,
    )
    sse_heartbeat_s: int = param(
        15, name="sse.heartbeat_s", description=t("param.streamHeartbeat"), ge=1
    )
    sse_thread_replay_events: int = param(
        500,
        name="sse.thread_replay_events",
        description=(t("param.streamReplay")),
        ge=1,
    )
    sse_max_connections: int = param(
        200,
        name="sse.max_connections",
        description=t("param.streamsPerProcess"),
        ge=1,
        restart=True,
    )
    maintainer_lease_s: float = param(
        30.0,
        name="maintainer.lease_s",
        description=t("param.maintainerLease"),
        gt=0,
        restart=True,
    )
    pod_reap_interval_s: float = param(
        600.0, name="maintainer.pod_reap_interval_s", description=t("param.orphanInterval"), gt=0
    )
    subagent_max_running: int = param(
        3,
        name="subagent.max_running",
        description=t("param.subagentsRunning"),
        ge=1,
    )
    subagent_max_per_run: int = param(
        6,
        name="subagent.max_per_run",
        description=t("param.subagentsPerRun"),
        ge=1,
    )

    sandbox_enabled: bool = param(
        False,
        name="sandbox.enabled",
        description=t("param.sandboxOn"),
    )
    opensandbox_sbx_url: str = param(
        "http://opensandbox-sbx:8080",
        name="sandbox.server_url",
        description=t("param.sandboxUrl"),
        restart=True,
    )
    opensandbox_bench_url: str = param(
        "",
        name="sandbox.bench_server_url",
        description=(t("param.benchUrl")),
        restart=True,
    )
    opensandbox_timeout_s: float = param(
        200.0,
        name="sandbox.timeout_s",
        description=t("param.sandboxStart"),
        gt=0,
        restart=True,
    )
    sandbox_event_retention_days: int = param(
        90, name="sandbox.event_retention_days", description=t("param.sandboxLogDays"), ge=1
    )
    sandbox_default_image: str = param(
        "atlas-sandbox:dev",
        name="sandbox.default_image",
        description=t("param.sandboxImage"),
        restart=True,
    )
    sandbox_cpu_request: str = param(
        "250m", name="sandbox.cpu_request", description=t("param.sandboxCpuRequest")
    )
    sandbox_cpu_limit: str = param(
        "2", name="sandbox.cpu_limit", description=t("param.sandboxCpuLimit")
    )
    sandbox_memory_request: str = param(
        "512Mi", name="sandbox.memory_request", description=t("param.sandboxMemoryRequest")
    )
    sandbox_memory_limit: str = param(
        "4Gi", name="sandbox.memory_limit", description=t("param.sandboxMemoryLimit")
    )
    sandbox_ephemeral_storage_limit: str = param(
        "10Gi",
        name="sandbox.ephemeral_storage_limit",
        description=(t("param.sandboxDisk")),
    )
    sandbox_quota_per_agent: int = param(
        50,
        name="sandbox.quota_per_agent",
        description=(t("param.sandboxesPerAgent")),
        ge=0,
    )
    sandbox_create_concurrency: int = param(
        4,
        name="sandbox.create_concurrency",
        description=t("param.coldStarts"),
        ge=0,
        restart=True,
    )
    sandbox_idle_ttl_s: float = param(
        1800.0,
        name="sandbox.idle_ttl_s",
        description=t("param.sandboxIdle"),
        gt=0,
    )
    sandbox_poll_min_s: float = param(
        0.3, name="sandbox.poll_min_s", description=t("param.pollMin"), gt=0
    )
    sandbox_poll_max_s: float = param(
        2.0,
        name="sandbox.poll_max_s",
        description=t("param.pollMax"),
        gt=0,
    )
    sandbox_output_limit_bytes: int = param(
        100_000,
        name="sandbox.output_limit_bytes",
        description=t("param.outputLimit"),
        ge=1_000,
    )
    sandbox_stall_cpu_pct: float = param(
        2.0,
        name="sandbox.stall_cpu_pct",
        description=t("param.stallCpu"),
        ge=0,
    )
    sandbox_usage_scope: Literal["sandbox", "node"] = param(
        "node",
        name="sandbox.usage_scope",
        description=(t("param.cpuScope")),
        restart=True,
    )
    sandbox_binding_cache_s: float = param(
        2.0,
        name="sandbox.binding_cache_s",
        description=t("param.sandboxCache"),
        ge=0,
        restart=True,
    )

    opensandbox_cli_url: str = param(
        "http://opensandbox-cli:8080",
        name="cli.server_url",
        description=t("param.cliUrl"),
        restart=True,
    )
    cli_bridge_port: int = param(
        8900,
        name="cli.bridge_port",
        description=t("param.bridgePort"),
        ge=1,
        restart=True,
    )
    cli_default_image: str = param(
        "",
        name="cli.default_image",
        description=t("param.cliImage"),
    )
    cli_default_adapters: dict[str, str] = param(
        {"claude-code": "node /opt/acp-cli/bin/claude-acp"},
        name="cli.default_adapters",
        description=t("param.cliAdapters"),
    )
    cli_sessions_per_pod: int = param(
        4,
        name="cli.sessions_per_pod",
        description=t("param.sessionsPerPod"),
        ge=1,
    )
    cli_cpu_request: str = param(
        "250m", name="cli.cpu_request", description=t("param.podCpuRequest")
    )
    cli_cpu_limit: str = param("2", name="cli.cpu_limit", description=t("param.podCpuLimit"))
    cli_memory_request: str = param(
        "512Mi", name="cli.memory_request", description=t("param.podMemoryRequest")
    )
    cli_memory_limit: str = param(
        "4Gi", name="cli.memory_limit", description=t("param.podMemoryLimit")
    )
    cli_ephemeral_storage_limit: str = param(
        "10Gi", name="cli.ephemeral_storage_limit", description=t("param.podDisk")
    )
    cli_ready_timeout_s: float = param(
        120.0,
        name="cli.ready_timeout_s",
        description=t("param.bridgeReady"),
        gt=0,
    )
    cli_pod_idle_ttl_s: float = param(
        3600.0,
        name="cli.pod_idle_ttl_s",
        description=t("param.podIdle"),
        gt=0,
    )
    cli_ws_connect_timeout_s: float = param(
        10.0, name="cli.ws_connect_timeout_s", description=t("param.bridgeTimeout"), gt=0
    )
    cli_prompt_idle_timeout_s: float = param(
        600.0,
        name="cli.prompt_idle_timeout_s",
        description=(t("param.cliIdle")),
        gt=0,
    )
    cli_tool_idle_timeout_s: float = param(
        600.0,
        name="cli.tool_idle_timeout_s",
        description=t("param.cliToolIdle"),
        gt=0,
    )
    browser_view_port: int = param(
        6080,
        name="browser.view_port",
        description=t("param.viewPort"),
        ge=1,
        restart=True,
    )

    memory_base_url: str = param(
        "",
        name="memory.base_url",
        description=(t("param.memoryUrl")),
        restart=True,
    )
    memory_timeout_s: float = param(
        10.0, name="memory.timeout_s", description=t("param.memoryTimeout"), gt=0, restart=True
    )
    memory_user_scope: str = param(
        "user",
        name="memory.user_scope",
        description=t("param.memoryUserScope"),
    )
    memory_topic_max_chars: int = param(
        2_000,
        name="memory.topic_max_chars",
        description=t("param.topicSize"),
        ge=100,
    )
    memory_resident_budget_chars: int = param(
        6_000,
        name="memory.resident_budget_chars",
        description=t("param.residentBudget"),
        ge=0,
    )
    memory_max_writes_per_run: int = param(
        8,
        name="memory.max_writes_per_run",
        description=t("param.memoryWrites"),
        ge=0,
    )
    memory_backfill_idle_s: float = param(
        1_800.0,
        name="memory.backfill_idle_s",
        description=t("param.backfillIdle"),
        ge=0,
    )
    memory_backfill_scan_s: float = param(
        60.0, name="memory.backfill_scan_s", description=t("param.backfillInterval"), gt=0
    )
    memory_backfill_batch: int = param(
        20, name="memory.backfill_batch", description=t("param.backfillBatch"), ge=1
    )
    memory_backfill_min_chars: int = param(
        12,
        name="memory.backfill_min_chars",
        description=t("param.backfillMin"),
        ge=0,
    )
    memory_backfill_input_chars: int = param(
        24_000,
        name="memory.backfill_input_chars",
        description=t("param.backfillText"),
        ge=1_000,
    )
    memory_backfill_max_writes: int = param(
        8, name="memory.backfill_max_writes", description=t("param.backfillWrites"), ge=0
    )
    memory_backfill_max_failures: int = param(
        3,
        name="memory.backfill_max_failures",
        description=t("param.backfillFailures"),
        ge=1,
    )

    mcp_gateway_url: str = param(
        "",
        name="mcp.gateway_url",
        description=(t("param.mcpUrl")),
        restart=True,
    )
    mcp_metadata_ttl_s: float = param(
        5.0,
        name="mcp.metadata_ttl_s",
        description=t("param.mcpMetadataCache"),
        ge=0,
        restart=True,
    )
    mcp_access_ttl_s: float = param(
        30.0,
        name="mcp.access_ttl_s",
        description=t("param.mcpAccessCache"),
        ge=0,
        restart=True,
    )
    mcp_call_timeout_s: float = param(
        60.0,
        name="mcp.call_timeout_s",
        description=(t("param.mcpCallTimeout")),
        gt=0,
    )
    mcp_max_result_chars: int = param(
        100_000,
        name="mcp.max_result_chars",
        description=t("param.mcpResultLimit"),
        ge=1_000,
    )

    skill_base_url: str = param(
        "",
        name="skill.base_url",
        description=t("param.skillUrl"),
        restart=True,
    )
    skill_status_ttl_s: float = param(
        5.0,
        name="skill.status_ttl_s",
        description=t("param.skillStatusCache"),
        ge=0,
        restart=True,
    )
    skill_platform_services: dict[str, str] = param(
        {
            "business-alerts": "business-alerts",
            "report-dashboards": "report-dashboards",
            "teamflow": "teamflow-flows",
            "wiki": "wiki",
        },
        name="skill.platform_services",
        description=t("param.skillServices"),
    )
    knowledge_base_url: str = param(
        "",
        name="knowledge.base_url",
        description=(t("param.knowledgeUrl")),
    )
    knowledge_mcp_service: str = param(
        "knowledge",
        name="knowledge.mcp_service",
        description=t("param.knowledgeMcpName"),
    )
    knowledge_timeout_s: float = param(
        30.0, name="knowledge.timeout_s", description=t("param.knowledgeTimeout"), gt=0
    )
    coderepo_url: str = param(
        "",
        name="coderepo.url",
        description=t("param.repoUrl"),
    )
    coderepo_timeout_s: float = param(
        15.0, name="coderepo.timeout_s", description=t("param.repoTimeout"), gt=0
    )
    message_url: str = param(
        "",
        name="message.url",
        description=t("param.messageUrl"),
        restart=True,
    )
    message_timeout_s: float = param(
        20.0,
        name="message.timeout_s",
        gt=0,
        description=t("param.messageTimeout"),
    )
    web_base_url: str = param(
        "",
        name="web.base_url",
        description=(t("param.webUrl")),
    )
    bot_idle_hours: int = param(
        24,
        name="bot.idle_hours",
        ge=1,
        description=t("param.botIdle"),
    )
    reminder_wait_s: int = param(
        60,
        name="reminder.wait_s",
        ge=0,
        description=t("param.remindAfter"),
    )
    schedule_min_interval_minutes: int = param(
        5,
        name="schedule.min_interval_minutes",
        ge=1,
        le=1440,
        description=t("param.scheduleInterval"),
    )
    schedule_max_enabled_per_user: int = param(
        20,
        name="schedule.max_enabled_per_user",
        ge=1,
        description=t("param.scheduleMax"),
    )
    schedule_keep_days: int = param(
        90,
        name="schedule.keep_days",
        ge=1,
        description=t("param.scheduleKeep"),
    )
    reminder_min_run_s: int = param(
        180,
        name="reminder.min_run_s",
        ge=0,
        description=t("param.remindTook"),
    )
    device_gateway_url: str = param(
        "",
        name="device.gateway_url",
        description=t("param.deviceUrl"),
        restart=True,
    )
    device_gateway_timeout_s: float = param(
        10.0,
        name="device.gateway_timeout_s",
        description=t("param.deviceTimeout"),
        gt=0,
        restart=True,
    )
    device_pairing_ttl_s: int = param(
        600, name="device.pairing_ttl_s", description=t("param.pairingTtl"), ge=60
    )
    preview_token_ttl_s: int = param(
        3600,
        name="preview.token_ttl_s",
        description=t("param.previewTtl"),
        ge=60,
    )

    @property
    def prompt_cache_ttl_s(self) -> float:
        return 3600.0 if self.prompt_cache_ttl == "1h" else 300.0

    @property
    def workspace_configured(self) -> bool:
        return bool(self.oss_bucket)

    def oss_login(self) -> tuple[str, str] | None:
        return self.login_pair("oss_access_key_id", "oss_access_key_secret")


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
