from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atlas_appconfig import AppSettings, code_default, param
from pydantic import AfterValidator, Field, SecretStr, field_validator
from pydantic_settings import SettingsConfigDict


# .env 在仓库根，但 alembic 是从 server/ 目录运行的 —— 相对路径会读不到。
def _repo_root() -> Path:
    """仓库根：往上第一个有 uv.lock 的目录 —— 目录层级调整后不用改。
    装进镜像（site-packages）后找不到，退回原来的 parents[3]，行为不变。"""
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ROOT = _repo_root()


def _known_timezone(value: str) -> str:
    # 保存时就报错：写错的时区名不该等到每一轮装配时才失败
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:  # 它是 KeyError，pydantic 只收 ValueError
        raise ValueError(f"未知的时区：{value}") from exc
    return value


class Settings(AppSettings):
    """Atlas 服务端的设置，分两类（atlas_appconfig/live.py）：

        部署配置   运维管的、和安全有关的：连自己的库和 Redis（含口令）及连接池、各种密钥和令牌、
                   对象存储、本 Pod 的身份和角色、遥测管道、对外域名。来自配置文件 / K8s Secret
        系统参数   其余全部（param 字段）：并发、超时、沙箱规格、各服务的地址……值在应用配置里，
                   运营中心「系统参数」改，几秒内生效（标了「重启生效」的要等重启）。
                   ★ 不从环境变量读；部署时的初始值见 deploy/local/params/atlas.json

    ★ 连接池为什么是部署配置：应用配置存在这个库里，要先按这里的连接参数连上库才读得到。
    """

    config_name = "agent"
    model_config = SettingsConfigDict(env_file=_REPO_ROOT / ".env", extra="ignore")

    # ══════════════════════════════════════════ 部署配置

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
    #: 一致。空 = 运营接口没启用（一律 403）：租户份额、沙箱模板、系统参数都改不了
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
    #: CLI 会话经网关调服务时带上它，网关验签后给上游写这一轮的 auth-uid。空 = 不签
    mcp_identity_grant_secret: SecretStr | None = None
    #: 调设备网关内部接口、接本机会话的服务令牌（与网关的 ATLAS_DEVICEGW_INTERNAL_TOKEN 一致）
    device_gateway_token: SecretStr | None = None

    # 会话工作区（对象存储，S3 协议：阿里云 OSS 的 S3 兼容端点、MinIO、AWS S3 同一份实现）。
    # ★ 没配 bucket = **没有文件能力**。不回落任何内存实现 —— 那会让模型以为自己有持久工作区，
    #   写进去的东西 run 结束即弃，而它收不到任何提示。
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
    skill_cache_dir: Path = _REPO_ROOT / "var" / "cache" / "skill"

    # 遥测（可观测性设计 §02）：只往 Collector 发，不直连任何后端；Collector 是唯一的收口点，
    # 也是唯一该做脱敏的地方。默认关：opentelemetry-api 没装 SDK 时是 no-op。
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

    # web 前端的来源。浏览器直连 API（SSE 经代理有缓冲风险），故必须放行跨源。生产改为实际域名，
    # **不要**用 "*"：allow_credentials 与通配符同时使用会被浏览器拒绝。
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    #: 预览站点的对外地址（不含路径）。None = 与 API 同址。
    #: ★ 生产建议配独立域名：同址时隔离完全依赖 CSP sandbox 头（doc/detail/file-preview.html §07）。
    preview_base_url: str | None = None

    # ── 应用配置 key 的代码默认值（runtime_config.py；不从环境变量读，测试可以构造时传）──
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

    # ══════════════════════════════════════════ 系统参数（应用配置）

    # ── 模型 ──
    model_timeout_s: float = param(
        120.0,
        name="model.timeout_s",
        description="单次模型调用的超时（秒；流式时是两段数据之间的最大间隔）。不是一轮的上限",
        gt=0,
    )
    model_platform_url: str = param(
        "http://127.0.0.1:8090",
        name="model.platform_url",
        description="模型管理平台的集群内地址：取智能体的客户端 Key 和可用模型、平台服务模型的 Key",
        restart=True,
    )
    model_gateway_url: str = param(
        "http://127.0.0.1:8091/universal",
        name="model.gateway_url",
        description=(
            "模型网关通用接口的地址：模型调用都连它（Pod 里的 CLI 也连它，ANTHROPIC_BASE_URL）。"
            "一律按 Anthropic 格式发，线路是哪种格式由网关转换"
        ),
    )
    model_platform_timeout_s: float = param(
        10.0, name="model.platform_timeout_s", description="调模型管理平台的超时（秒）", gt=0
    )

    # ── 用户中心、KMS ──
    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        description="用户中心开放接口的集群内地址（内网免令牌，请求头 X-Caller-App 即应用身份）",
        restart=True,
    )
    uc_app_code: str = param(
        "atlas",
        name="uc.app_code",
        description=(
            "本应用在用户中心的应用编码（出站请求头 X-Caller-App）。不是显示名："
            "要改时与用户中心里的编码一起改"
        ),
        restart=True,
    )
    authz_snapshot_ttl_s: float = param(
        300.0,
        name="uc.authz_ttl_s",
        description="授权快照（操作码 / 菜单 / 账号状态）的进程内缓存秒数：收回授权最多滞后这么久",
        ge=0,
    )
    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        description="密钥管理服务的集群内地址：沙箱 execd、bridge 令牌交它加解密",
        restart=True,
    )
    kms_rewrap_interval_s: float = param(
        86_400.0,
        name="kms.rewrap_interval_s",
        description="多久把旧版本加密的令牌换新一次（秒，KMS 每年轮换）；0 = 不做",
        ge=0,
        restart=True,
    )

    # ── 提示词与上下文管理（doc/context-management-design.html）──
    prompt_timezone: Annotated[str, AfterValidator(_known_timezone)] = param(
        "Asia/Shanghai",
        name="prompt.timezone",
        description="系统提示词里「今天是哪天」按这个时区算（IANA 名，如 Asia/Shanghai）",
    )
    prompt_cache_ttl: Literal["5m", "1h"] = param(
        "5m",
        name="prompt.cache_ttl",
        description=(
            "前缀缓存的有效期（5m 或 1h）：缓存标记按它打；距上次回复超过它，缓存必然失效，"
            "顺手清旧工具结果"
        ),
    )
    context_result_limit_tokens: int = param(
        32_000,
        name="context.result_limit_tokens",
        description="单条工具结果的上限（token，约 2.5 字符一个）：超过就外置成文件",
        ge=1_000,
    )
    context_batch_cap_tokens: int = param(
        80_000,
        name="context.batch_cap_tokens",
        description="一批工具结果的总量上限（token）：超过时从最大的开始外置",
        ge=1_000,
    )
    context_window_fallback: int = param(
        128_000,
        name="context.window_fallback",
        description="模型平台里查不到窗口时按这个窗口清理和压缩（token；偏保守：猜小了只是压得早）",
        ge=8_000,
    )
    deferred_tools_min_count: int = param(
        20,
        name="context.deferred_tools_min_count",
        description="MCP 工具超过这么多个时改为按需加载（tool_search）",
        ge=1,
    )
    deferred_tools_min_tokens: int = param(
        10_000,
        name="context.deferred_tools_min_tokens",
        description="MCP 工具定义总量超过这么多 token 时改为按需加载（tool_search）",
        ge=1,
    )
    titling_timeout_s: float = param(
        3.0, name="title.timeout_s", description="生成会话标题的超时（秒），超时用问题开头", gt=0
    )
    approval_judge_timeout_s: float = param(
        60.0,
        name="judge.timeout_s",
        description="自动模式判断器一次判断（含复核）的超时（秒）。超时退回请示用户",
        gt=0,
    )

    # ── run 执行（doc/horizontal-scaling-design.html、design-run-dispatch.html）──
    max_concurrent_runs: int = param(
        32,
        name="run.max_concurrent",
        description=(
            "本实例同时执行的 run 上限。满了就不接（run 留在库里给别的实例的兜底任务），挂起的不占"
        ),
        ge=0,
    )
    run_lease_s: float = param(
        30.0,
        name="run.lease_s",
        description=(
            "run 租约时长（秒）：持有者每 1/3 周期续一次，进程死掉后最多这么久被别的实例接管。"
            "不是 run 的时长上限"
        ),
        gt=0,
        restart=True,
    )
    run_recovery_interval_s: float = param(
        10.0,
        name="run.recovery_interval_s",
        description=(
            "兜底任务的间隔（秒）：满了没接的、发版交出来的、崩溃后租约过期的 run 都靠它接走"
        ),
        gt=0,
        restart=True,
    )
    run_recovery_queued_s: float = param(
        5.0,
        name="run.recovery_queued_s",
        description="排队超过这么久（秒）还没人接，才算兜底候选（不和请求那条路抢刚排队的）",
        ge=0,
    )
    drain_timeout_s: float = param(
        60.0,
        name="run.drain_timeout_s",
        description=(
            "停机时等 run 走到安全点交接的上限（秒）。要小于 Pod 的 terminationGracePeriodSeconds"
        ),
        gt=0,
    )
    run_events_ttl_s: int = param(
        86_400,
        name="run.events_ttl_s",
        description="run 事件流在 Redis 里留多久（秒）",
        ge=60,
        restart=True,
    )
    sse_heartbeat_s: int = param(
        15, name="sse.heartbeat_s", description="会话流的心跳间隔（秒）", ge=1
    )
    sse_thread_replay_events: int = param(
        500,
        name="sse.thread_replay_events",
        description=(
            "会话流首次订阅时最多回放多少条历史事件（只作用于首连；带游标的重连补齐缺口不受它限）"
        ),
        ge=1,
    )
    sse_max_connections: int = param(
        200,
        name="sse.max_connections",
        description="单个进程允许的并发 SSE 连接数；超了对新连接明确 503（可重试）",
        ge=1,
        restart=True,
    )
    maintainer_lease_s: float = param(
        30.0,
        name="maintainer.lease_s",
        description="维护者（全局单例任务）的选主租约（秒）",
        gt=0,
        restart=True,
    )
    pod_reap_interval_s: float = param(
        600.0, name="maintainer.pod_reap_interval_s", description="孤儿 Pod 回收的间隔（秒）", gt=0
    )
    subagent_max_running: int = param(
        3,
        name="subagent.max_running",
        description="同时执行（排队 / 运行中）的 SubAgent 上限；挂起中的不算",
        ge=1,
    )
    subagent_max_per_run: int = param(
        6,
        name="subagent.max_per_run",
        description="一轮（整棵 run 树）累计可派出的 SubAgent 数（层数不设上限，靠它防无限派）",
        ge=1,
    )

    # ── 原生沙箱：OpenSandbox（doc/sandbox-opensandbox-design.html）──
    sandbox_enabled: bool = param(
        False,
        name="sandbox.enabled",
        description="原生智能体的 Shell 沙箱。关着时勾了 bash 的智能体在装配期明确报错",
    )
    opensandbox_sbx_url: str = param(
        "http://opensandbox-sbx:8080",
        name="sandbox.server_url",
        description="原生沙箱的 OpenSandbox lifecycle server（opensandbox-sbx）地址",
        restart=True,
    )
    opensandbox_bench_url: str = param(
        "",
        name="sandbox.bench_server_url",
        description=(
            "评测档沙箱（root、根可写，只给评测用）的 lifecycle server 地址；空 = 没有评测档"
        ),
        restart=True,
    )
    opensandbox_timeout_s: float = param(
        200.0,
        name="sandbox.timeout_s",
        description="建沙箱等它 Running 的上限（秒），要盖过 OpenSandbox 侧的创建超时",
        gt=0,
        restart=True,
    )
    sandbox_event_retention_days: int = param(
        90, name="sandbox.event_retention_days", description="沙箱生命周期日志保留多少天", ge=1
    )
    sandbox_default_image: str = param(
        "atlas-sandbox:dev",
        name="sandbox.default_image",
        description="原生沙箱的默认镜像",
        restart=True,
    )
    sandbox_cpu_request: str = param(
        "250m", name="sandbox.cpu_request", description="每个原生沙箱的 CPU request（如 250m）"
    )
    sandbox_cpu_limit: str = param(
        "2", name="sandbox.cpu_limit", description="每个原生沙箱的 CPU limit（如 2）"
    )
    sandbox_memory_request: str = param(
        "512Mi", name="sandbox.memory_request", description="每个原生沙箱的内存 request（如 512Mi）"
    )
    sandbox_memory_limit: str = param(
        "4Gi", name="sandbox.memory_limit", description="每个原生沙箱的内存 limit（如 4Gi）"
    )
    sandbox_ephemeral_storage_limit: str = param(
        "10Gi",
        name="sandbox.ephemeral_storage_limit",
        description=(
            "根目录可写（开放档）时容器层最多写多少（如 10Gi），超了驱逐、下一条命令重建；空 = 不限"
        ),
    )
    sandbox_quota_per_agent: int = param(
        50,
        name="sandbox.quota_per_agent",
        description=(
            "每个数字员工同时存在的沙箱上限（以数字员工为权限的会话一个会话一个）；0 = 不限"
        ),
        ge=0,
    )
    sandbox_create_concurrency: int = param(
        4,
        name="sandbox.create_concurrency",
        description="同时冷启动几个沙箱 / 会话 Pod（全部实例合计，多出来的排队）；0 = 不限",
        ge=0,
        restart=True,
    )
    sandbox_idle_ttl_s: float = param(
        1800.0,
        name="sandbox.idle_ttl_s",
        description="原生沙箱闲置多久回收（秒；没有运行中的命令、最近没有命令和文件操作）",
        gt=0,
    )
    sandbox_poll_min_s: float = param(
        0.3, name="sandbox.poll_min_s", description="命令轮询的最短间隔（秒，有输出时贴着它）", gt=0
    )
    sandbox_poll_max_s: float = param(
        2.0,
        name="sandbox.poll_max_s",
        description="命令轮询的最长间隔（秒，没输出时放慢到它）",
        gt=0,
    )
    sandbox_output_limit_bytes: int = param(
        100_000,
        name="sandbox.output_limit_bytes",
        description="回给模型的命令输出上限（字节，头尾各一半）",
        ge=1_000,
    )
    sandbox_stall_cpu_pct: float = param(
        2.0,
        name="sandbox.stall_cpu_pct",
        description="卡死判定：命令长时间没有新输出、且这段时间容器 CPU 一直低于它（百分比）",
        ge=0,
    )
    sandbox_usage_scope: Literal["sandbox", "node"] = param(
        "node",
        name="sandbox.usage_scope",
        description=(
            "execd /metrics 的 CPU 统计口径：node = 整个节点（OpenSandbox 1.1.1）；"
            "sandbox = 沙箱自己的 cgroup（1.2.0 设了资源上限时）。整节点口径时卡死判定不下结论"
        ),
        restart=True,
    )
    sandbox_binding_cache_s: float = param(
        2.0,
        name="sandbox.binding_cache_s",
        description="「这个业务绑着哪个沙箱」在进程内缓存多久（秒）",
        ge=0,
        restart=True,
    )

    # ── 会话 Pod：OpenSandbox 的 opensandbox-cli（设计 §11）──
    opensandbox_cli_url: str = param(
        "http://opensandbox-cli:8080",
        name="cli.server_url",
        description="CLI 智能体会话 Pod 的 lifecycle server（opensandbox-cli）地址",
        restart=True,
    )
    cli_bridge_port: int = param(
        8900,
        name="cli.bridge_port",
        description="bridge 在 Pod 内监听的端口：第 n 个槽位用它 + n",
        ge=1,
        restart=True,
    )
    cli_default_image: str = param(
        "",
        name="cli.default_image",
        description="新建 CLI 智能体（「编程助手」模板）没填镜像时用的镜像（镜像随部署变）",
    )
    cli_default_adapters: dict[str, str] = param(
        {"claude-code": "node /opt/acp-cli/bin/claude-acp"},
        name="cli.default_adapters",
        description="新建 CLI 智能体没填适配器时，按 CLI 类型用的适配器命令",
    )
    cli_sessions_per_pod: int = param(
        4,
        name="cli.sessions_per_pod",
        description="一个会话 Pod 至多服务几个 CLI 会话（满了另建一个 Pod，仍受每人配额约束）",
        ge=1,
    )
    cli_cpu_request: str = param(
        "250m", name="cli.cpu_request", description="每个会话 Pod 的 CPU request"
    )
    cli_cpu_limit: str = param("2", name="cli.cpu_limit", description="每个会话 Pod 的 CPU limit")
    cli_memory_request: str = param(
        "512Mi", name="cli.memory_request", description="每个会话 Pod 的内存 request"
    )
    cli_memory_limit: str = param(
        "4Gi", name="cli.memory_limit", description="每个会话 Pod 的内存 limit"
    )
    cli_ephemeral_storage_limit: str = param(
        "10Gi", name="cli.ephemeral_storage_limit", description="每个会话 Pod 的容器层写入上限"
    )
    cli_ready_timeout_s: float = param(
        120.0,
        name="cli.ready_timeout_s",
        description="等 bridge 就绪（拉起 agent + initialize 完成）的上限（秒）",
        gt=0,
    )
    cli_pod_idle_ttl_s: float = param(
        3600.0,
        name="cli.pod_idle_ttl_s",
        description="会话 Pod 闲置多久回收（秒）：会话没有没结束的 run，且最近一次结束超过这么久",
        gt=0,
    )
    cli_ws_connect_timeout_s: float = param(
        10.0, name="cli.ws_connect_timeout_s", description="连 bridge 的握手超时（秒）", gt=0
    )
    cli_prompt_idle_timeout_s: float = param(
        600.0,
        name="cli.prompt_idle_timeout_s",
        description=(
            "CLI 两条 update 之间的最大静默（秒，在等模型）—— CLI 卡死的唯一探测器。长会话冷算首包"
            "可达 3 分钟，低于它会把在干活的一轮当卡死取消"
        ),
        gt=0,
    )
    cli_tool_idle_timeout_s: float = param(
        600.0,
        name="cli.tool_idle_timeout_s",
        description="有工具在执行时的最大静默（秒，长命令可以很久没有输出）",
        gt=0,
    )
    browser_view_port: int = param(
        6080,
        name="browser.view_port",
        description="沙箱里画面服务（websockify）的端口",
        ge=1,
        restart=True,
    )

    # ── 跨会话记忆（doc/memory-design.html §4–§6）──
    memory_base_url: str = param(
        "",
        name="memory.base_url",
        description=(
            "记忆服务的集群内地址。空 = 没接入：不登记、不加载、不补记，「记忆」工具标为不可用"
        ),
        restart=True,
    )
    memory_timeout_s: float = param(
        10.0, name="memory.timeout_s", description="调记忆服务的超时（秒）", gt=0, restart=True
    )
    memory_user_scope: str = param(
        "user",
        name="memory.user_scope",
        description="「用户」作用域在记忆服务里的编码（关联主键字段 uid，打开数据权限开关）",
    )
    memory_topic_max_chars: int = param(
        2_000,
        name="memory.topic_max_chars",
        description="单个主题的大小上限（字符）：给模型的软上限，超了照样能写，由会话后补记拆小",
        ge=100,
    )
    memory_resident_budget_chars: int = param(
        6_000,
        name="memory.resident_budget_chars",
        description="常驻主题合计的预算（字符）：超过时排在后面的改为按需加载",
        ge=0,
    )
    memory_max_writes_per_run: int = param(
        8,
        name="memory.max_writes_per_run",
        description="每轮最多写入记忆几次（保存 + 遗忘）",
        ge=0,
    )
    memory_backfill_idle_s: float = param(
        1_800.0,
        name="memory.backfill_idle_s",
        description="会话空闲多久后补记（秒；归档的会话不等）",
        ge=0,
    )
    memory_backfill_scan_s: float = param(
        60.0, name="memory.backfill_scan_s", description="多久扫一次需要补记的会话（秒）", gt=0
    )
    memory_backfill_batch: int = param(
        20, name="memory.backfill_batch", description="一次扫描最多处理几个会话", ge=1
    )
    memory_backfill_min_chars: int = param(
        12,
        name="memory.backfill_min_chars",
        description="新内容短于这么多字就跳过补记（按字符算，中文很密）",
        ge=0,
    )
    memory_backfill_input_chars: int = param(
        24_000,
        name="memory.backfill_input_chars",
        description="送给抽取模型的会话正文上限（字符，取最近的部分）",
        ge=1_000,
    )
    memory_backfill_max_writes: int = param(
        8, name="memory.backfill_max_writes", description="一次补记最多写入几条", ge=0
    )
    memory_backfill_max_failures: int = param(
        3,
        name="memory.backfill_max_failures",
        description="连续失败这么多次就不再自动重试这个会话（有新消息后重新计数）",
        ge=1,
    )

    # ── MCP（doc/mcp-design.html 第二版）──
    mcp_gateway_url: str = param(
        "",
        name="mcp.gateway_url",
        description=(
            "MCP 网关的集群内地址：服务地址是 {它}/mcp/{服务名}，工具定义都从网关读。"
            "空 = 没接入：引用了 MCP 工具的智能体保存与运行都明确报错"
        ),
        restart=True,
    )
    mcp_metadata_ttl_s: float = param(
        60.0,
        name="mcp.metadata_ttl_s",
        description="网关元数据（服务、工具定义、复核结论）的进程内缓存秒数",
        ge=0,
        restart=True,
    )
    mcp_access_ttl_s: float = param(
        30.0,
        name="mcp.access_ttl_s",
        description="「主体能用哪些服务 + 主体的 Key」的进程内缓存秒数",
        ge=0,
        restart=True,
    )
    mcp_call_timeout_s: float = param(
        60.0,
        name="mcp.call_timeout_s",
        description=(
            "单次 tools/call 的上限（秒，单个服务可以单独设）。超时交给模型，不打死整个 run"
        ),
        gt=0,
    )
    mcp_max_result_chars: int = param(
        100_000,
        name="mcp.max_result_chars",
        description="单个 MCP 文本结果的上限（字符）。要大于上下文的外置阈值（约 80 000 字符）",
        ge=1_000,
    )

    # ── 技能、知识库、代码仓库、本机 CLI ──
    skill_base_url: str = param(
        "",
        name="skill.base_url",
        description="技能应用的集群内地址。空 = 没接入：技能引用必须带版本号，描述以 slug 兜底",
        restart=True,
    )
    skill_status_ttl_s: float = param(
        60.0,
        name="skill.status_ttl_s",
        description="技能可变状态（状态、下架清单）的缓存秒数；已发布版本的内容不受它影响",
        ge=0,
        restart=True,
    )
    skill_index_budget_chars: int = param(
        2000,
        name="skill.index_budget_chars",
        description="一个智能体所挂技能描述的总长上限（字符）—— 描述常驻每一轮上下文",
        ge=100,
    )
    knowledge_base_url: str = param(
        "",
        name="knowledge.base_url",
        description=(
            "知识库服务的集群内地址。空 = 没接入：绑定了知识库的智能体保存与运行都会明确报错"
        ),
    )
    knowledge_mcp_service: str = param(
        "knowledge",
        name="knowledge.mcp_service",
        description="知识库在 MCP 网关上登记的平台服务名：CLI 智能体经网关的 /mcp/{它} 调知识库",
    )
    knowledge_timeout_s: float = param(
        30.0, name="knowledge.timeout_s", description="调知识库的超时（秒）", gt=0
    )
    coderepo_url: str = param(
        "",
        name="coderepo.url",
        description="代码仓库服务的集群内地址。空 = 没接入：凭据页不显示代码仓库账号",
    )
    coderepo_timeout_s: float = param(
        15.0, name="coderepo.timeout_s", description="调代码仓库的超时（秒）", gt=0
    )
    device_gateway_url: str = param(
        "",
        name="device.gateway_url",
        description="设备网关的集群内地址。空 = 没部署：本机 CLI 智能体建不了会话（照常能配对）",
        restart=True,
    )
    device_gateway_timeout_s: float = param(
        10.0,
        name="device.gateway_timeout_s",
        description="调设备网关的超时（秒）",
        gt=0,
        restart=True,
    )
    device_pairing_ttl_s: int = param(
        600, name="device.pairing_ttl_s", description="配对码的有效期（秒，只能用一次）", ge=60
    )
    preview_token_ttl_s: int = param(
        3600,
        name="preview.token_ttl_s",
        description="文件预览令牌的空闲有效期（秒）：每次命中续期，放着这么久没有请求才失效",
        ge=60,
    )

    @property
    def prompt_cache_ttl_s(self) -> float:
        return 3600.0 if self.prompt_cache_ttl == "1h" else 300.0

    @property
    def workspace_configured(self) -> bool:
        """对象存储是否可用。假则整个文件能力关闭。"""
        return bool(self.oss_bucket)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
