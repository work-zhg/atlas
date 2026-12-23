"""知识库服务的设置（doc/atlas-rag-design.html），分两类（atlas_appconfig/live.py）：

    部署配置   运维管的、和安全有关的：连自己的库、Redis、向量库、对象存储（含口令）及连接池，
               运营接口的密钥，本 Deployment 的推理线程数，遥测管道。来自配置文件 / K8s Secret
    系统参数   其余全部（param 字段）：各服务的地址、用哪个模型、超时、入库的批量……值在应用配置里，
               运营中心「系统参数」改，几秒内生效（标了「重启生效」的要等重启）。
               ★ 不从环境变量读；部署时的初始值见 deploy/local/params/knowledge.json

★ 对象存储、Redis 与运行时共用同一组变量名（AliasChoices）：本机开发只有一份 .env。
  部署时可以用 `ATLAS_KB_*` 单独给。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from atlas_appconfig import AppSettings, code_default, param
from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["KnowledgeSettings", "get_settings"]


def _repo_root() -> Path:
    """仓库根：往上第一个有 uv.lock 的目录 —— 目录层级调整后不用改。
    装进镜像（site-packages）后找不到，退回原来的 parents[3]，行为不变。"""
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


def _alias(*names: str) -> AliasChoices:
    return AliasChoices(*names)


#: 服务级客户端 Key 的写法「客户端类型:编码」（models/model_platform.py parse_client）；空 = 没配
_CLIENT = r"^([^:\s]+:[^:\s]+)?$"


class KnowledgeSettings(AppSettings):
    config_name = "knowledge"
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_KB_",
        env_file=_REPO_ENV,
        extra="ignore",
        populate_by_name=True,
    )

    # ══════════════════════════════════════════ 部署配置

    #: 知识库库。与运行时、配置服务同一实例上的另一个 database。
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_knowledge"
    #: 每个进程的数据库连接池：常驻 db_pool_size 个，忙时再多开 db_max_overflow 个；都占满时新请求
    #: 最多等 db_pool_timeout_s，等不到回 503。各服务的池加起来要小于 PostgreSQL 的 max_connections
    db_pool_size: int = 20
    db_max_overflow: int = 20
    db_pool_timeout_s: float = 30.0
    #: Redis：查询向量缓存、暂停标记、锁，和（没单独配时）Celery 的任务队列
    redis_url: str = "redis://localhost:6380/3"
    #: 任务队列放到别的 Redis 实例；不配就用 redis_url。★ 切换前先等队列排空：旧队列里的任务
    #: 不会搬过去（入库中的文档由巡检重新投递，还在排队的不会）。API 和 worker 要一起切
    celery_broker_url: str | None = None
    #: 向量库。与记忆共用一个 Qdrant 实例，collection 分开（kb_ 前缀）。
    qdrant_url: str = Field(
        default="http://127.0.0.1:6333",
        validation_alias=_alias("ATLAS_KB_QDRANT_URL", "MEMORY_QDRANT_URL"),
    )
    qdrant_api_key: SecretStr | None = None

    # ── 对象存储（原始文件）────────────────────────────────────────────────
    oss_endpoint: str | None = Field(
        default=None, validation_alias=_alias("ATLAS_KB_OSS_ENDPOINT", "OSS_ENDPOINT")
    )
    oss_bucket: str | None = Field(
        default=None, validation_alias=_alias("ATLAS_KB_OSS_BUCKET", "OSS_BUCKET")
    )
    oss_access_key_id: SecretStr | None = Field(
        default=None, validation_alias=_alias("ATLAS_KB_OSS_ACCESS_KEY_ID", "OSS_ACCESS_KEY_ID")
    )
    oss_access_key_secret: SecretStr | None = Field(
        default=None,
        validation_alias=_alias("ATLAS_KB_OSS_ACCESS_KEY_SECRET", "OSS_ACCESS_KEY_SECRET"),
    )
    oss_addressing_style: Literal["auto", "path", "virtual"] = Field(
        default="auto",
        validation_alias=_alias("ATLAS_KB_OSS_ADDRESSING_STYLE", "OSS_ADDRESSING_STYLE"),
    )
    oss_region: str = Field(
        default="us-east-1", validation_alias=_alias("ATLAS_KB_OSS_REGION", "OSS_REGION")
    )
    #: 桶内前缀
    oss_prefix: str = "_knowledge"

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None
    #: fastembed 模型目录。None = fastembed 默认（<tmp>/fastembed_cache，镜像预装的位置）
    model_cache_dir: str | None = None
    #: 本地向量模型（ONNX）每次推理用几个线程。None = 机器的核数。worker 的入库是并行的
    #: （几篇文档 × 几组），每次推理都用满全部核会把整机吃满、拖慢在线检索，部署时给 worker 设小。
    #: ★ 跟着各 Deployment 的 CPU 规格走、api 和 worker 不一样，所以是部署配置
    embed_threads: int | None = None

    # ── 遥测（与 atlas-server 同一套约定）───────────────────────────────
    #: 关闭时零副作用：不装 TracerProvider，埋点退化成官方保证的 no-op
    otel_enabled: bool = False
    otel_endpoint: str = "http://127.0.0.1:4318"
    otel_service_name: str = "atlas-knowledge"
    #: 内容采集档位：off = 只记 id / 分数 / 排名；io = 加查询与最终结果正文；
    #: full = 再加各环节候选的正文。正文只写进 langfuse.observation.input/output
    #: （Collector 给 Jaeger 的那一路会删掉），默认 off
    otel_capture_content: Literal["off", "io", "full"] = "off"
    otel_content_max_chars: int = 32_768

    # ══════════════════════════════════════════ 代码里定的（不从环境变量读）

    #: 默认向量模型（fastembed，本地 ONNX）。★ 与镜像里预下载的一致，跟着镜像改
    embedding_model: str = code_default("BAAI/bge-small-zh-v1.5")
    #: 重排模型（fastembed 交叉编码）。★ 不预装（约 1GB），首次使用时下载到 model_cache_dir
    rerank_model: str = code_default("BAAI/bge-reranker-base")

    # ══════════════════════════════════════════ 系统参数（应用配置）

    # ── 用户中心（库级权限 = 数据编码 AtlasKnowledgeBase，见 access/perms.py；内网身份传递 §3、§8）
    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description="用户中心的地址（授权快照、库级权限、用户姓名）",
    )
    uc_app_code: str = param(
        "atlas",
        name="uc.app_code",
        restart=True,
        description=(
            "知识库在用户中心的应用编码（知识库属于 Atlas 应用）：调用户中心、模型平台时写进"
            "请求头 X-Caller-App"
        ),
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description="授权快照（操作码）在进程里缓存多久（秒）：收回权限最多滞后这么久",
    )
    data_level_ttl_s: float = param(
        10.0,
        name="uc.data_level_ttl_s",
        restart=True,
        ge=0,
        description=(
            "库级权限（某人对某库的级别、可读哪些库）在进程里缓存多久（秒）：撤权最多滞后这么久；"
            "0 = 不缓存，只合并同时到的相同查询"
        ),
    )

    # ── HTTP
    http_keep_alive_s: int = param(
        100,
        name="http.keep_alive_s",
        restart=True,
        ge=1,
        description=(
            "空闲的入站连接保持多久（秒）。要比前面代理的后端空闲连接时间（集群内 Traefik 默认"
            " 90 秒）长，否则代理复用到刚被关掉的连接就是 502"
        ),
    )
    http_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = param(
        "WARNING",
        name="http.log_level",
        restart=True,
        description=(
            "出站请求（httpx）的日志级别。INFO 时每个出站请求一行，压测几分钟就把容器日志"
            "轮转掉，报错的堆栈跟着丢了"
        ),
    )

    # ── 模型平台（agent-platform/doc/design/model-gateway-design.html）：各用途用平台上事先
    #    建好的服务级客户端 Key（客户端类型:编码）调模型网关，本服务不持有供应商 Key
    model_platform_url: str = param(
        "",
        name="model.platform_url",
        restart=True,
        description=(
            "模型平台的地址（取服务级客户端 Key）。空 = 只用镜像里的本地向量、重排模型，"
            "没有对话模型（入库增强、查询理解不做）"
        ),
    )
    model_gateway_url: str = param(
        "",
        name="model.gateway_url",
        restart=True,
        description=(
            "模型网关的地址：对话连 {地址}/universal/v1/messages，向量、重排连"
            " {地址}/v1/embeddings、/v1/rerank。接了模型平台就必须配"
        ),
    )
    chat_client: str = param(
        "",
        name="model.chat_client",
        pattern=_CLIENT,
        description=(
            "入库增强、查询理解用的客户端 Key（客户端类型:编码，如 Service:knowledge-chat）"
        ),
    )
    enrich_model: str = param(
        "",
        name="model.enrich_model",
        description=(
            "入库增强（上下文补全、表格摘要）用的对话模型，要在上面那把 Key 的可用模型里。"
            "空 = 不做增强"
        ),
    )
    query_model: str = param(
        "",
        name="model.query_model",
        description="查询理解（挑库、改写、多表述）用的对话模型。空 = 同入库增强",
    )
    embedding_client: str = param(
        "",
        name="model.embedding_client",
        pattern=_CLIENT,
        restart=True,
        description="远程向量模型用的客户端 Key：建库时可选的远程向量模型 = 这把 Key 的可用模型",
    )
    rerank_client: str = param(
        "",
        name="model.rerank_client",
        pattern=_CLIENT,
        restart=True,
        description="远程重排模型用的客户端 Key：建库时可选的远程重排模型 = 这把 Key 的可用模型",
    )
    model_key_ttl_s: float = param(
        60.0,
        name="model.key_ttl_s",
        restart=True,
        ge=0,
        description=(
            "客户端 Key 缓存多久（秒）：Key 被重置后最多滞后这么久（网关回 401 时马上重取）"
        ),
    )
    remote_model_timeout_s: float = param(
        60.0,
        name="model.remote_timeout_s",
        restart=True,
        gt=0,
        description="调远程向量、重排模型的超时（秒）",
    )
    llm_timeout_s: float = param(
        60.0,
        name="model.chat_timeout_s",
        gt=0,
        description="入库增强调对话模型的超时（秒）；失败重试 3 次",
    )
    chat_thinking_tokens: int = param(
        4096,
        name="model.chat_thinking_tokens",
        ge=0,
        description=(
            "思考关不掉的对话模型（如 qwen4），max_tokens 上再给思考留多少 token："
            "思考也算在 max_tokens 里，不留的话正文会被挤没"
        ),
    )

    # ── 检索
    query_timeout_s: float = param(
        5.0,
        name="retrieval.query_timeout_s",
        gt=0,
        description=(
            "查询理解（挑库、改写、多表述）的超时（秒）。它在用户等着的路径上，不重试，"
            "超时或失败就按原问题检索"
        ),
    )
    query_embedding_ttl_s: int = param(
        600,
        name="retrieval.query_embedding_ttl_s",
        ge=0,
        description="查询向量缓存多久（秒）",
    )
    trace_url_template: str = param(
        "",
        name="retrieval.trace_url_template",
        description="前端「查看链路」的地址模板，{trace_id} 会被替换；空 = 不显示链接",
    )

    # ── 入库（单个文件大小、单库文档数、分段长度、增强并发的上限在 document/limits.py）
    embedding_batch: int = param(
        32, name="ingest.embedding_batch", ge=1, description="入库时一批向量化多少段"
    )
    ingest_bulk_threshold: int = param(
        5,
        name="ingest.bulk_threshold",
        ge=1,
        description="一次上传超过这么多篇走批量队列：和别人零星的上传轮流入库",
    )
    ingest_sweep_interval_s: float = param(
        60.0,
        name="ingest.sweep_interval_s",
        restart=True,
        ge=0,
        description=(
            "入库巡检多久跑一次（秒）：把停在入库中间状态、却没有任务在做的文档重新投递"
            "（worker 被杀后的恢复）。0 = 不跑"
        ),
    )

    @property
    def storage_configured(self) -> bool:
        return bool(self.oss_bucket)


@lru_cache
def get_settings() -> KnowledgeSettings:
    return KnowledgeSettings()
