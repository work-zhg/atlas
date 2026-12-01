from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AnyHttpUrl, BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# .env 在仓库根，但 alembic 是从 server/ 目录运行的 —— 相对路径会读不到。
def _repo_root() -> Path:
    """仓库根：往上第一个有 uv.lock 的目录 —— 目录层级调整后不用改。
    装进镜像（site-packages）后找不到，退回原来的 parents[3]，行为不变。"""
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ROOT = _repo_root()


class CredentialProfileIn(BaseModel):
    """一份出站凭据档案（c4-model/agent/code-credentials.html）：注入方式 + 主机 + 凭据 + 谁能用。

    ★ 来自部署的 Secret（CREDENTIAL_PROFILES 环境变量，JSON：code → 档案），不进 YAML、不进库。
    ★ git over HTTPS 是 basic 的一种用法；私有 npm / PyPI 源、API token 按 bearer 或 api_key 写。
    ★ 加载时逐个校验，有一个不合规就启动失败，不跳过。
    """

    auth: Literal["basic", "bearer", "api_key"]
    #: 凭据注入到哪些主机（只认 HTTPS）
    hosts: list[str] = Field(min_length=1)
    secret: SecretStr
    #: basic 的用户名
    username: str | None = None
    #: api_key 注入到哪个请求头
    header: str | None = None
    #: 谁能用：会话创建者（Atlas 用户 id）、建会话的业务应用。至少写一项；两项都写时都要满足
    users: list[str] = []
    apps: list[str] = []
    #: 会话 Pod 里 git 提交的作者（用这份凭据推代码的机器人账号）。不给就用 CLI 默认
    author_name: str | None = None
    author_email: str | None = None

    @model_validator(mode="after")
    def _valid(self) -> CredentialProfileIn:
        if not self.users and not self.apps:
            raise ValueError("凭据档案必须限定 users 或 apps 至少一项：都不写等于谁都能用")
        if not self.secret.get_secret_value():
            raise ValueError("凭据档案的 secret 不能为空")
        if self.auth == "basic" and not self.username:
            raise ValueError("basic 档案要给出 username")
        if self.auth == "api_key" and not self.header:
            raise ValueError("api_key 档案要给出注入的请求头 header")
        return self


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_REPO_ROOT / ".env", extra="ignore")

    database_url: str
    #: 本进程的数据库连接池：常驻 db_pool_size 个，忙时再多开 db_max_overflow 个；
    #: 都占满时新请求最多等 db_pool_timeout_s，等不到回 503（main.py）。
    #: ★ 跑着的 run 只在读写时短暂借连接，不常占；跟着 max_concurrent_runs 调的是峰值时
    #:   同时开跑、写检查点的量。各服务的池加起来要小于 PostgreSQL 的 max_connections
    #:   （deploy/server/10-infra.yaml：300）
    db_pool_size: int = 20
    db_max_overflow: int = 20
    db_pool_timeout_s: float = 30.0
    redis_url: str
    #: 共享连接池（redisx.RedisComponent）里短命令那个池的连接上限，和用满时等空出连接的上限
    redis_max_connections: int = 100
    redis_pool_timeout_s: float = 10.0

    #: 单次模型调用的超时（流式时是两段数据之间的最大间隔）。不是一轮的上限
    model_timeout_s: float = 120.0

    # ── 身份与鉴权（doc/auth-permission-design.html、doc/identity-propagation-design.html）──
    #: 身份一律来自请求头（网关按登录态写入 X-Uid；业务应用调用时写它的用户），缺 X-Uid 一律 401；
    #: 操作码与数据权限按 X-Auth-Uid 取用户中心授权快照（见 auth/dependency.py）。没有免鉴权的模式
    #: 用户中心开放接口。内网免令牌：请求头 X-Caller-App 即应用身份
    uc_base_url: str = "http://127.0.0.1:8030"
    #: 本应用在用户中心的应用编码（uc_app.code），出站请求头 X-Caller-App 写它。
    #: 编码不是显示名：产品改名不必改它；要改时与用户中心里的编码一起改（数字员工设计 §7.4）
    uc_app_code: str = "atlas"
    #: 授权快照（操作码 / 菜单 / 账号状态）的进程内缓存
    authz_snapshot_ttl_s: float = 300.0
    #: 密钥管理服务 KMS（c4-model/kms/design-kms.html 接入 4）：沙箱的 execd、bridge 令牌交它加解密
    #: （密钥 atlas.sandbox-token，调用方 = uc_app_code）。只在集群内
    kms_url: str = "http://127.0.0.1:8110"
    #: 维护者多久把旧版本加密的令牌换新一次（KMS 每年轮换）；0 = 不做
    kms_rewrap_interval_s: float = 86_400.0
    #: 运营接口（/ops/v1，c4-model/agent/code-ops.html）的签名密钥，和运营中心里登记 Atlas 时的
    #: 一致。空 = 运营接口没启用（一律 403）：租户份额、沙箱模板、系统参数都改不了
    ops_api_key: SecretStr | None = None

    default_model: str = "claude-sonnet-5"
    #: 系统提示词里「今天是哪天」按这个时区算（IANA 名）。Pod 默认是 UTC，不设的话北京时间
    #: 0–8 点模型会以为还是昨天
    prompt_timezone: str = "Asia/Shanghai"

    @field_validator("prompt_timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        # 启动时就报错：写错的时区名不该等到每一轮装配时才失败
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:  # 它是 KeyError，pydantic 只收 ValueError
            raise ValueError(f"未知的时区：{value}") from exc
        return value

    # ── 上下文管理（doc/context-management-design.html）─────────────────
    #: 单条工具结果的上限（tokens，按 2.5 字符 / token 粗估，约 80 000 字符）：超过就外置
    context_result_limit_tokens: int = 32_000
    #: 一批工具结果的总量上限（tokens）：超过时从最大的开始外置
    context_batch_cap_tokens: int = 80_000
    #: 前缀缓存的有效期。两处共用这一个值：缓存中间件按它打 cache_control；上下文管理
    #: 据它判断「距上次回复超过有效期 → 缓存必然失效，顺手清旧工具结果」。
    #: Anthropic 只接受 5m / 1h 两档。
    prompt_cache_ttl: Literal["5m", "1h"] = "5m"
    #: 模型平台和模型目录里都查不到窗口时，按这个窗口清理和压缩（偏保守：猜小了只是压得早）
    context_window_fallback: int = Field(default=128_000, ge=8_000)
    #: MCP 工具超过这么多个、或定义总量超过这么多 tokens 时改为按需加载（tool_search）
    deferred_tools_min_count: int = 20
    deferred_tools_min_tokens: int = 10_000
    titling_timeout_s: float = 3.0
    # ── 自动模式的判断器（kernel/middleware/auto_judge.py）──────────────
    #: 模型按平台服务模型配置（service_model「自动模式判断器」）取 Key 和模型
    #: 一次判断（含复核）的超时。超时按判断器出错处理：退回请示用户，不替用户做决定
    approval_judge_timeout_s: float = 60.0

    max_concurrent_runs_per_user: int = 3
    run_events_ttl_s: int = 86_400
    sse_heartbeat_s: int = 15
    #: 会话流首次订阅时最多回放多少条历史事件。
    #:
    #: ★ 这个上限是 thread 流**必须**有的东西，不是调优项。订阅单位从 run 换成
    #:   thread 之后，一条流可以横跨几百轮对话 —— 没有它，打开一个老会话就是
    #:   往前端灌几万个事件，页面直接卡死。run 流不需要它是因为它天然只有一轮
    #:   的量。
    #:
    #: ★ 只作用于**首连**（没有 Last-Event-ID 的那次）。带游标的重连要补齐的是
    #:   缺口，那个量由断线时长决定，不该被这里截断。
    sse_thread_replay_events: int = 500
    #: 单个进程允许的并发 SSE 连接数。
    #:
    #: ★ 一个会话一条流，多标签页放大 —— 每条 SSE 占一个 Redis 连接。不设限
    #:   的话耗尽后表现为「所有 HTTP 请求一起变慢」，而根因在一批挂着的长连接。
    #:   宁可对第 N+1 个明确 503：它是可重试的，而慢到超时不是。
    sse_max_connections: int = 200

    # ── 横向扩展（doc/horizontal-scaling-design.html）──────────────
    #: 进程角色：api 只接请求与 SSE（并发上限为 0，它接到的 run 由别的实例的兜底任务接走）；
    #: runner 只执行 run；all 两者都做（小规模部署 / 本机开发）。
    server_role: Literal["api", "runner", "all"] = "all"
    #: 实例 id（run 租约的 owner）。空 = 启动时按 主机名-pid-随机串 生成。
    #: ★ 必须每个进程不同：同名的两个实例会互相续对方的租约。
    instance_id: str = ""
    #: run 租约时长。持有者每 1/3 周期续一次；进程死掉后最多这么久被别的实例接管。
    #: ★ 租约是「进程还活着」的心跳，不是 run 的时长上限：活着就一直续。
    #:   会话串行锁（Redis）的 TTL 也取它 —— 锁跟着租约续，持有者死了锁随之过期。
    run_lease_s: float = 30.0
    #: 本实例同时执行的 run 上限。满了就不接（派发不报错，run 留在库里给兜底任务）。挂起的不占。
    max_concurrent_runs: int = 32
    #: 兜底任务的间隔（design-run-dispatch.html 原理 2）：每个实例都跑，各自加 ±30% 的抖动错开。
    #: 满了没接的、发版交出来的、崩溃后租约过期的、续跑信号丢了的 run，都靠它接走。
    run_recovery_interval_s: float = 10.0
    #: 排队超过这么久还没人接，才算兜底候选。★ 不碰刚排队的：请求那条路从建 run 到本实例
    #: 抢锁只有几毫秒，兜底任务不该和它抢 —— run 要确实跟着请求走
    run_recovery_queued_s: float = 5.0
    #: 停机时等 run 走到安全点交接的上限。超过的直接中止并交接（丢最近一个工具轮次）。
    #: ★ 不是 run 的超时：它限制的是进程多久必须退出。要小于 K8s 的
    #:   terminationGracePeriodSeconds，留出关连接与 flush 遥测的时间。
    drain_timeout_s: float = 60.0
    #: 维护者（全局单例任务）的选主租约与节拍。
    maintainer_lease_s: float = 30.0
    #: 孤儿 Pod 回收的间隔（只有维护者做）。
    pod_reap_interval_s: float = 600.0

    #: 原生智能体的 Shell 沙箱。关闭时勾了 bash 的智能体在装配期明确报错，
    #: 不静默少装 execute（§13.2）
    sandbox_enabled: bool = False

    # ── 原生沙箱：OpenSandbox（doc/sandbox-opensandbox-design.html）────────
    #: ★ 沙箱的建删交给 OpenSandbox 的 lifecycle server（opensandbox-sbx 实例）；按会话的判断
    #:   （复用、配额、镜像、回收）在 Atlas。server 自己仍不碰 K8s。
    opensandbox_sbx_url: AnyHttpUrl = AnyHttpUrl("http://opensandbox-sbx:8080")
    opensandbox_sbx_api_key: SecretStr = SecretStr("")
    #: 创建会等到沙箱 Running 才返回（OpenSandbox 侧 sandbox_create_timeout_seconds），这里要盖过它
    opensandbox_timeout_s: float = 200.0
    #: lifecycle server 所在的命名空间：发布沙箱模板时写那里的 ConfigMap、滚动重启那里的 Deployment
    opensandbox_namespace: str = "opensandbox-system"
    #: 沙箱生命周期日志（sandbox_event）保留多久
    sandbox_event_retention_days: int = 90
    #: 整桶的静态 PVC（运维预建，写穿式 S3 CSI）。每个沙箱按 subPath 把这个人的整个前缀挂到 /data
    sandbox_pvc: str = "atlas-oss"
    sandbox_default_image: str = "atlas-sandbox:dev"
    #: 智能体可指定的沙箱镜像前缀。★ 任意镜像 = 任意代码以会话身份跑在集群里
    sandbox_image_allow_prefixes: list[str] = []
    sandbox_cpu_request: str = "250m"
    sandbox_cpu_limit: str = "2"
    sandbox_memory_request: str = "512Mi"
    sandbox_memory_limit: str = "4Gi"
    #: 根目录可写（开放档）：容器层最多写多少，超了驱逐这个沙箱、下一条命令重建。空 = 不限
    sandbox_ephemeral_storage_limit: str = "10Gi"
    #: 每用户同时存在的沙箱上限，原生沙箱与 会话 Pod 合计。★ 先数再建：软上限（§13）
    sandbox_quota_per_user: int = 10
    #: 每个数字员工同时存在的沙箱上限（以数字员工为权限的会话一个会话一个，比人多得多）；0 = 不限。
    #: 租户份额照样兜底
    sandbox_quota_per_agent: int = 50
    #: 原生沙箱闲置多久回收（没有运行中的命令、最近没有命令和文件操作）
    sandbox_idle_ttl_s: float = 1800.0
    #: 会话 Pod 闲置多久回收：会话没有没结束的 run，且最近一次结束超过这么久。Pod 重建代价低
    #: （HOME 持久化、工作区在对象存储），长期不用的会话不该一直占着资源和配额
    cli_pod_idle_ttl_s: float = 3600.0
    #: 命令轮询节奏：有输出时贴着最小值，没有输出时逐步放慢到最大值（§8.2）
    sandbox_poll_min_s: float = 0.3
    sandbox_poll_max_s: float = 2.0
    #: 回给模型的命令输出：头尾各一半
    sandbox_output_limit_bytes: int = 100_000
    #: 卡死判定：本命令连续 cli_tool_idle_timeout_s 没有新输出，且这段时间容器 CPU 一直低于它
    sandbox_stall_cpu_pct: float = 2.0
    #: execd /metrics 的 CPU 统计口径：OpenSandbox 1.1.1 读宿主的 /proc，是整个节点的数字（node）；
    #: 1.2.0 在设了资源上限时才是沙箱自己的 cgroup（sandbox）。整节点口径时卡死判定不下结论
    sandbox_usage_scope: Literal["sandbox", "node"] = "node"
    #: 「这个业务绑着哪个沙箱」在进程内缓存多久（工作区每次读写文件都要问）。本进程的写入立即作废
    sandbox_binding_cache_s: float = 2.0

    # ── 评测档沙箱：OpenSandbox 的 opensandbox-bench 实例（root、根可写）──────────────
    #: ★ 只给评测用：Terminal-Bench 这类题目按 root 设计。不配地址 = 这个部署没有评测档，
    #:   profile=bench 的智能体执行命令时报「沙箱启动失败」
    opensandbox_bench_url: AnyHttpUrl | None = None
    opensandbox_bench_api_key: SecretStr = SecretStr("")
    #: 评测档可用的镜像前缀。与 sandbox_image_allow_prefixes 分开：root 档的放行面单独管
    sandbox_bench_image_allow_prefixes: list[str] = []
    #: 评测档沙箱的出网代理（http://用户:口令@主机:端口）。★ 只注入评测档：题目按「能上网」设计
    #:   （校验时还要从 GitHub 装 uv），而部署环境未必直连得了。空 = 不设代理
    sandbox_bench_proxy: SecretStr = SecretStr("")

    # ── 会话 Pod：OpenSandbox 的 opensandbox-cli 实例（doc/sandbox-opensandbox-design.html §11）──
    opensandbox_cli_url: AnyHttpUrl = AnyHttpUrl("http://opensandbox-cli:8080")
    opensandbox_cli_api_key: SecretStr = SecretStr("")
    #: bridge 在 Pod 内监听的端口：一个 Pod 里按会话起多个 bridge，第 n 个槽位用 cli_bridge_port + n
    cli_bridge_port: int = 8900
    #: 在界面上新建 CLI 智能体（「编程助手」模板）时，没填镜像 / 适配器就用这里的：
    #: 镜像随部署变（版本号），不能写死在前端
    cli_default_image: str = ""
    cli_default_adapters: dict[str, str] = {"claude-code": "node /opt/acp-cli/bin/claude-acp"}
    #: 一个会话 Pod 至多服务几个 CLI 会话（每个会话一对 bridge + CLI，CLI 一个就要几百 MB 内存）。
    #: 满了另建一个 Pod，仍受每人配额约束
    cli_sessions_per_pod: int = 4
    cli_cpu_request: str = "250m"
    cli_cpu_limit: str = "2"
    cli_memory_request: str = "512Mi"
    cli_memory_limit: str = "4Gi"
    cli_ephemeral_storage_limit: str = "10Gi"
    #: 等 bridge 就绪（/readyz：拉起 agent + initialize 完成）的上限。★ 模板合并会丢掉容器的
    #: readinessProbe，所以由 Atlas 自己等；不等的话第一轮必然连不上 bridge
    cli_ready_timeout_s: float = 120.0
    #: 真 CLI 的模型接入（claude-code 认 ANTHROPIC_*）。key 不在这里：在 atlas-cli 命名空间的
    #: Secret atlas-cli-model 里，由 会话 Pod 模板以文件挂进 Pod，entrypoint 读出后交给 bridge
    cli_model_base_url: str = ""
    cli_model_name: str = ""
    #: 出站凭据档案：code → CredentialProfileIn（JSON，来自 Secret CREDENTIAL_PROFILES）
    credential_profiles: dict[str, CredentialProfileIn] = {}

    # ── 沙箱浏览器（c4-model/agent/browser/design-browser.html）────────────
    #: 登录态的加密密钥：{版本: base64 编码的 32 字节}（JSON，来自 Secret）。最大的版本用来加密，
    #: 旧版本只用来解密 —— 换钥匙时加一个新版本、旧的留着。空 = 这个部署不能开浏览器
    browser_state_keys: dict[int, SecretStr] = {}
    #: 画面口令的派生密钥：口令 = HMAC(它, sandbox_uuid)。不存，转发画面时任何实例都能再算出来
    browser_view_secret: SecretStr = SecretStr("")
    #: 浏览器沙箱镜像、浏览器 CLI 镜像、浏览器技能（slug@版本）的默认值；运行期配置
    #: browser.sandbox_image / browser.cli_image / browser.skill 改了，下一个新建的沙箱就用新的
    browser_sandbox_image: str = ""
    browser_cli_image: str = ""
    browser_skill: str = ""
    #: 模型能看图时再带上的 computer use 技能（slug@版本）；运行期配置 browser.computer_use_skill
    browser_computer_use_skill: str = ""
    #: 沙箱里画面服务（websockify）的端口
    browser_view_port: int = 6080

    # ── acp 执行环境（acp 详设 §11）────────────────────────────────
    #: 握手超时。Pod 刚被调度时会慢（镜像拉取），比普通 HTTP 宽松。
    cli_ws_connect_timeout_s: float = 10.0
    #: 两条 update 之间的最大静默（在等模型）—— CLI 卡死的唯一探测器。
    #: ★ 一轮本身没有时间上限：CLI 在干活就不中断。open 时下发为 bridge 的 idleS。
    #: 等模型时 CLI 不吐任何 update：长会话缓存过期后冷算首包可达 3 分钟
    #: （57k token + 18 张截图实测 176s），门槛低于它会把在干活的一轮当卡死取消。
    cli_prompt_idle_timeout_s: float = 600.0
    #: 有工具在执行时的最大静默（长命令可以很久没有输出）。下发为 bridge 的 toolIdleS。
    cli_tool_idle_timeout_s: float = 600.0

    # ── SubAgent（detail/subagent.html §06）──────────────────────────
    # 准入控制**与普通 run 分开计**，且必须是全局的：acp SubAgent 各吃一个
    # Pod，按 run 各自限流的话并发会话数一乘就爆（10 个会话 × 2 = 20 个 Pod）。
    #
    # ★ 派 SubAgent 一律挂起，没有「当场等一会儿」：spawn 立刻返回，父 run 落成
    #   suspended，子 run 跑完再叫醒它（与审批同一条路，contracts/suspension.py）。
    #: 全进程同时执行（排队 / 运行中）的子 run 上限。挂起中的不算 —— 它不占进程。
    subagent_max_running: int = 3
    #: 一轮（以用户输入的那个 run 为根的整棵 run 树）累计可派出的 SubAgent 数。
    #:
    #: ★ 按整棵树数：SubAgent 可以继续派 SubAgent、层数不设上限，而挂起中的不占
    #:   上面的并发名额 —— 没有它，一条「A 派 A 再派 A……」的链会一直跑下去。
    #:   也防「在每个规划点派一批合法尺寸的 SubAgent」累计起来远超并发限制。
    subagent_max_per_run: int = 6

    # ── 会话工作区（对象存储） ──────────────────────────────────────
    # 走 S3 协议：阿里云 OSS 的 S3 兼容端点、MinIO、AWS S3 同一份实现。
    #
    # ★ 没配 bucket = **没有文件能力**。不回落任何内存实现 —— 那会让模型
    #   以为自己有持久工作区，写进去的东西 run 结束即弃，而它收不到任何
    #   提示。宁可让文件工具结构性地不存在（模型看不到 = 不会去调）。
    oss_endpoint: str | None = None
    oss_bucket: str | None = None
    #: 桶内的环境前缀。多环境共用一个桶时靠它隔离。
    oss_root: str = "atlas"
    oss_access_key_id: SecretStr | None = None
    oss_access_key_secret: SecretStr | None = None
    #: MinIO 等自建服务常用 path-style；阿里云 OSS / AWS 用 virtual-hosted。
    oss_addressing_style: Literal["auto", "path", "virtual"] = "auto"
    oss_region: str = "us-east-1"
    #: 单个文件上传的上限（MB）。运行期可改（workspace.upload_max_mb，runtime_config.py），
    #: 这里是默认值。
    #: ★ 上传经 server 中转、整个读进内存再写：调大要顾及 server 的内存
    workspace_upload_max_mb: int = 10
    #: 每人工作空间的存储配额（MB，0 = 不限）。运行期可改（workspace.quota_mb）
    workspace_quota_mb: int = 0

    @property
    def prompt_cache_ttl_s(self) -> float:
        return 3600.0 if self.prompt_cache_ttl == "1h" else 300.0

    @property
    def workspace_configured(self) -> bool:
        """对象存储是否可用。假则整个文件能力关闭。"""
        return bool(self.oss_bucket)

    # ── 跨会话记忆（doc/memory-design.html §4–§6）─────────────────────
    #
    # ★ 存储在记忆服务（atlas-memory）；Atlas 决定存什么、怎么取、冲突怎么解决。
    # ★ 记忆**绝不能成为会话的硬依赖**：记忆服务 / 用户中心不可用时，本会话暂时不用记忆
    #   （不加载、不写入），对话照常进行。
    #: 记忆服务地址。空 = 未接入：不登记、不加载、不补记，「记忆」工具标为不可用
    memory_base_url: str | None = None
    memory_timeout_s: float = 10.0
    #: 「用户」作用域的编码（记忆服务里配置，关联主键字段 uid，打开数据权限开关）
    memory_user_scope: str = "user"
    #: 单个主题的大小上限（字符）。★ 给 LLM 的软上限：超了照样能写，由会话后补记拆小（§4.2）
    memory_topic_max_chars: int = 2_000
    #: 常驻总预算（字符）：常驻主题合计超过它时，排在后面的改为按需加载（§5.2）
    memory_resident_budget_chars: int = 6_000
    #: 每轮最多写入几次（保存 + 遗忘），防止过程中存写得太多（§4.8）
    memory_max_writes_per_run: int = 8

    # 会话后补记（§4.5）
    #: 会话空闲多久后补记（归档的会话不等）
    memory_backfill_idle_s: float = 1_800.0
    #: 维护者多久扫一次需要补记的会话
    memory_backfill_scan_s: float = 60.0
    #: 一次扫描最多处理几个会话
    memory_backfill_batch: int = 20
    #: 新内容（用户与助手正文）短于这个字数就跳过，不值一次 LLM 调用。
    #: ★ 按字符数算，中文很密：「以后回复都用中文」只有 8 个字，却正是要记的那类话
    memory_backfill_min_chars: int = 12
    #: 送给抽取模型的会话正文上限（字符，取最近的部分）
    memory_backfill_input_chars: int = 24_000
    #: 一次补记最多写入几条
    memory_backfill_max_writes: int = 8
    #: 连续失败这么多次就不再自动重试这个会话（避免反复烧 LLM）；有新消息后重新计数
    memory_backfill_max_failures: int = 3

    # ── 遥测（可观测性设计 §02）────────────────────────────────────
    #
    # ★ 默认关。opentelemetry-api 在没装 SDK 时是 no-op，所以关着的时候
    #   埋点代码照常执行却不产生任何开销 —— 不需要在调用处写 if。
    #
    # ★ 只往 Collector 发，不直连任何后端。Collector 是唯一的收口点，也是
    #   唯一该做脱敏的地方（§02）：脱敏散在各来源里实现，等于每份都要维护、
    #   每份都可能漏，而新增来源默认是不设防的。
    #   Langfuse / Jaeger 是 Collector 配置里的 exporter，server 不知道
    #   它们存在 —— 这也是「Langfuse 是开关而不是依赖」的落地方式。
    otel_enabled: bool = False
    #: OTLP over HTTP 的基地址（Collector 的 4318）。
    otel_endpoint: str = "http://127.0.0.1:4318"
    otel_service_name: str = "atlas-server"
    #: 内容采集档位（langfuse-integration-design §9）：
    #:   off  —— 只有元数据：步骤、耗时、模型、token、工具名、错误类型
    #:   io   —— 再加 trace 的输入输出（用户消息、最终回答）与工具的参数和结果预览
    #:   full —— 再加每次模型调用的完整输入输出（含系统提示词与历史）
    #:
    #: ★ 默认 off，共享环境开启前要确认合规。这些内容里有用户的私有代码、.env 里的
    #:   密钥、内部文档片段 —— 一旦进了遥测管道，它们的留存期、访问控制、
    #:   备份策略就与业务数据完全脱钩，而遥测系统的访问面通常宽得多。
    #: ★ 兼容旧配置：true → full，false → off。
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

    # ── MCP（doc/mcp-design.html 第二版）──────────────────────────────
    #: MCP 网关地址。Atlas 和 Pod 里的 CLI 都只连它：服务地址是 {mcp_gateway_url}/mcp/{服务名}，
    #: 看不到上游。服务、工具定义都从网关读，Atlas 不自己发现工具；调用带这个智能体的 MCP Key。
    #: 空 = 没接入：引用了 MCP 工具的 Agent 保存与运行都明确报错
    mcp_gateway_url: str | None = None
    #: 网关元数据（服务、工具定义、复核结论）的进程内缓存时间。另在 Redis 留一份：网关暂时不可用
    #: 时装配照样能用缓存的定义
    mcp_metadata_ttl_s: float = 60.0
    #: 「主体能用哪些服务 + 主体的 Key」的进程内缓存时间。★ 只在内存里，不进 Redis
    mcp_access_ttl_s: float = 30.0
    #: 身份凭据（X-Identity-Grant）的签名密钥，与 MCP 网关的
    #: ATLAS_MCPGW_IDENTITY_GRANT_SECRET 一致。
    #: CLI 会话经网关调服务时带上它，网关验签后给上游写这一轮的 auth-uid（例如知识库据此判库级
    #: 权限）。空 = 不签：网关按 Key 的主体判，知识库那边只读得到公有库
    mcp_identity_grant_secret: SecretStr | None = None
    #: 单次 tools/call 的上限（全局默认，单个服务可用 call_timeout_s 覆盖）。
    #: 超时交给模型（「稍后重试或换一种方式」），不打死整个 run ——
    #: 一个 MCP 服务抖一下不该让整轮失败（MCP 详设 §06）。
    mcp_call_timeout_s: float = 60.0
    #: 单个文本结果的上限。★ 必须大于上下文管理的外置阈值（context_result_limit_tokens，
    #: 约 80 000 字符），否则会抢先裁掉本可完整外置的内容。
    mcp_max_result_chars: int = 100_000

    # ── 模型管理平台（agent-platform/doc/design/model-design.html）──────────
    #: 模型管理平台地址。每个智能体一把客户端 Key（客户端类型 Agent、编码 = 智能体 id），
    #: 编辑器、Run 开始、CLI 建会话时取 Key 和可用模型，带着 Key 调模型网关（model_gateway_url）；
    #: 会话标题、记忆补记、判断器按库里的平台服务模型配置（service_model 表）取 Key。
    #: 默认是本机开发的端口（make modelgw-serve）
    model_platform_url: str = "http://127.0.0.1:8090"
    #: 模型网关通用接口的地址（agent-platform/doc/design/model-gateway-design.html）：
    #: 模型调用都连它，Pod 里的 CLI 也连它（ANTHROPIC_BASE_URL）。一律按 Anthropic 格式发，
    #: 线路是哪种格式由网关转换。默认是本机开发的端口（make modelgw-gateway）
    model_gateway_url: str = "http://127.0.0.1:8091/universal"
    #: 调平台的超时
    model_platform_timeout_s: float = 10.0

    # ── 技能应用（atlas-skill）─────────────────────────────────────────
    #: 技能目录的来源。空 = 未接入：
    #:   · 技能引用必须带版本号，保存时不做存在性校验（兼容接入前的行为）
    #:   · 描述以 slug 兜底
    skill_base_url: str | None = None
    #: 可变状态（技能 status、下架清单）的缓存时间。
    #: ★ 已发布技能版本的内容不受它影响 —— 版本不可变，永久缓存。
    skill_status_ttl_s: float = 60.0
    #: 技能版本内容的磁盘缓存。进程重启不该让全部会话重新拉配置。
    skill_cache_dir: Path = _REPO_ROOT / "var" / "cache" / "skill"
    #: 单个 agent 所挂技能描述的总长上限 —— 描述常驻每一轮上下文（设计 §7.2）
    skill_index_budget_chars: int = 2000

    # ── 知识库服务（atlas-knowledge，doc/atlas-rag-design.html §10）──────
    #: 空 = 未接入：绑定了知识库的智能体保存与运行都会明确报错（不静默少装能力）。
    #: 原生智能体按这个地址调知识库的检索接口（/v1）
    knowledge_base_url: str | None = None
    #: 知识库在 MCP 网关上登记的平台服务名：CLI 智能体不直连知识库，经网关的 /mcp/{这个名字} 调
    #: knowledge_list / knowledge_search（deploy/server/mcp-knowledge.yaml）
    knowledge_mcp_service: str = "knowledge"
    knowledge_timeout_s: float = 30.0

    # ── 本机 CLI（agent-platform/doc/design/device-cli-design.html）──────────
    #: 设备网关的集群内地址（如 http://atlas-devicegw:8095）：查在线、登记会话、读本机文件。
    #: 连某个会话时直连设备所在的那个实例（在线表里有它的地址），不经这个地址。
    #: 空 = 没部署设备网关：本机 CLI 智能体建不了会话，「我的设备」照常能配对
    device_gateway_url: str | None = None
    #: 调设备网关内部接口、接本机会话的服务令牌（与网关的 ATLAS_DEVICEGW_INTERNAL_TOKEN 一致）
    device_gateway_token: SecretStr | None = None
    device_gateway_timeout_s: float = 10.0
    #: 配对码的有效期（只能用一次）
    device_pairing_ttl_s: int = 600
    #: 网页上看本机文件的大小上限（MB）。运行期配置 device.preview_max_mb / download_max_mb 的默认值
    device_preview_max_mb: int = 20
    device_download_max_mb: int = 200

    # web 前端的来源。浏览器直连 API（不走 Next 代理 —— SSE 经代理有缓冲风险），
    # 故必须放行跨源。生产改为实际域名，**不要**用 "*"：
    # allow_credentials 与通配符同时使用会被浏览器拒绝，且将来接鉴权就得改。
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    #: 文件预览令牌的空闲有效期。每次命中续期 —— 正在看的页面一直有效，
    #: 放着这么久没有任何请求才失效（doc/detail/file-preview.html §06）。
    preview_token_ttl_s: int = 3600
    #: 预览站点的对外地址（不含路径）。None = 与 API 同址。
    #: ★ 生产建议配独立域名：同址时隔离完全依赖 CSP sandbox 头（§07）。
    preview_base_url: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
