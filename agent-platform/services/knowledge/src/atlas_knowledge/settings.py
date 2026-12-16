"""知识库服务的设置（doc/atlas-rag-design.html）。

★ 对象存储、Redis 与运行时共用同一组变量名（AliasChoices）：本机开发只有一份 .env。
  部署时可以用 `ATLAS_KB_*` 单独给。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = ["KnowledgeSettings", "get_settings"]


def _repo_root() -> Path:
    """仓库根：往上第一个有 uv.lock 的目录 —— 目录层级调整后不用改。
    装进镜像（site-packages）后找不到，退回原来的 parents[3]，行为不变。"""
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


def _alias(*names: str) -> AliasChoices:
    return AliasChoices(*names)


class KnowledgeSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_KB_",
        env_file=_REPO_ENV,
        extra="ignore",
        populate_by_name=True,
    )

    #: 知识库库。与运行时、配置服务同一实例上的另一个 database。
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_knowledge"
    #: 每个进程的数据库连接池：常驻 db_pool_size 个，忙时再多开 db_max_overflow 个；都占满时新请求
    #: 最多等 db_pool_timeout_s，等不到回 503。各服务的池加起来要小于 PostgreSQL 的 max_connections
    db_pool_size: int = 20
    db_max_overflow: int = 20
    db_pool_timeout_s: float = 30.0
    #: Redis：Celery broker、查询向量缓存、暂停标记、锁。★ 与运行时同实例，不同 db 号。
    redis_url: str = "redis://localhost:6380/3"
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

    # ── 认证（内网身份传递 §3、§8；见 access/auth.py）────────────────────────────
    #: 缺 X-Uid 一律 401，操作码按 X-Auth-Uid 取用户中心授权快照（没有免鉴权的模式）
    #: 授权快照（操作码）的进程内缓存
    authz_ttl_s: float = 30.0
    #: 库级权限（某人对某库的级别、可读哪些库）的进程内缓存：撤权最多滞后这么久生效
    #: （本进程改权限时立即清）。0 = 不缓存，只合并同时到的相同查询
    data_level_ttl_s: float = 10.0
    #: 用户中心（库级权限 = 数据编码 AtlasKnowledgeBase，见 access/perms.py）。内网免令牌：
    #: 请求头 X-Caller-App: atlas 即应用身份
    uc_base_url: str = "http://127.0.0.1:8030"
    #: Atlas 在用户中心的应用编码（知识库属于 Atlas 应用），出站请求头 X-Caller-App 写它
    uc_app_code: str = "atlas"
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None
    #: 空闲的入站连接保持多久（秒）。★ 要比前面代理（集群内 Traefik，后端空闲连接默认 90 秒）长：
    #: 本服务先关、代理恰好复用这条连接就是 502（多知识集压测 2026-12-15）。uvicorn 默认只有 5 秒
    http_keep_alive_s: int = 100
    #: httpx / httpcore 的日志级别。INFO 时每个出站请求一行（检索一个库就两行），
    #: 压测几分钟就把容器日志轮转掉，报错的堆栈跟着丢了
    http_log_level: str = "WARNING"

    # ── 模型 ─────────────────────────────────────────────────────────────
    #: 默认向量模型（fastembed，本地 ONNX）。★ 与镜像里预下载的一致。
    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    #: 重排模型（fastembed 交叉编码）。★ 不预装（约 1GB），首次使用时下载到 model_cache_dir。
    rerank_model: str = "BAAI/bge-reranker-base"
    #: fastembed 模型目录。None = fastembed 默认（<tmp>/fastembed_cache，镜像预装的位置）
    model_cache_dir: str | None = None
    #: 远程向量、重排模型的调用超时（秒）。远程模型一律经模型平台，见下一节
    remote_model_timeout_s: float = 60.0
    #: 查询向量缓存秒数（同 Dify）
    query_embedding_ttl_s: int = 600
    #: 本地向量模型（ONNX）每次推理用几个线程。None = 机器的核数。worker 的入库是并行的
    #: （几篇文档 × 几组），每次推理都用满全部核会把整机吃满、拖慢在线检索，部署时给 worker 设小
    embed_threads: int | None = None

    # ── 模型平台（agent-platform/doc/design/model-gateway-design.html）───────
    #: 配了就经平台：各用途用平台上事先建好的服务级客户端 Key（客户端类型:编码），
    #: 带着它调模型网关。不持有供应商 Key。空 = 只有镜像里的本地向量、重排模型，没有对话模型
    #: （入库增强、查询理解降级为不做）
    model_platform_url: str | None = None
    #: 模型网关地址（经平台时：对话连通用入口 {地址}/universal/v1/messages，网关按线路转换格式；
    #: 向量、重排连 {地址}/v1/embeddings、/v1/rerank）
    model_gateway_url: str | None = None
    #: 入库增强、查询理解用的客户端 Key（如 Service:knowledge-chat）与模型；
    #: 查询理解的模型空 = 同入库增强
    chat_client: str | None = None
    enrich_model: str | None = None
    query_model: str | None = None
    #: 远程嵌入、重排用的客户端 Key：建库时可选的模型 = 这把 Key 的可用模型
    embedding_client: str | None = None
    rerank_client: str | None = None
    #: 客户端 Key 的缓存时间（秒）：Key 被重置后最多滞后这么久（网关回 401 时立即重取）
    model_key_ttl_s: float = 60.0

    # ── LLM（上下文补全、表格摘要、查询理解；doc/knowledge-enterprise-design.html）──
    #: 经模型平台调对话模型的超时（秒）
    llm_timeout_s: float = 60.0
    #: 思考关不掉的对话模型（平台登记的能力 always_on，如 qwen4），max_tokens 上再给思考留的预算：
    #: 思考也算在 max_tokens 里，不留的话正文会被挤没
    chat_thinking_tokens: int = 4096
    #: 查询理解（挑库、改写、多表述）的超时（秒）。它在用户等着的检索路径上、又是可选的：
    #: 不重试，超时或失败就按原问题检索（多知识集压测 2026-12-15：重试 3 次让每次检索多等 7 秒）
    query_timeout_s: float = 5.0
    #: 入库时 LLM 增强的并发调用数
    llm_concurrency: int = 4
    #: 上下文补全时作为固定前缀送给模型的文档正文上限（字符）；超出的长文档改用分段所在的邻近内容
    contextual_doc_chars: int = 30_000

    # ── 入库 ─────────────────────────────────────────────────────────────
    #: 自定义分段长度上限（同 Dify INDEXING_MAX_SEGMENTATION_TOKENS_LENGTH，按字符）
    max_segmentation_length: int = 4000
    upload_max_bytes: int = 50 * 1024 * 1024
    #: 单库文档数上限（入库第 ③ 步配额检查）
    max_documents_per_dataset: int = 5000
    #: 高质量索引的并行组数（同 Dify 的 10 组）
    embedding_parallel: int = 4
    embedding_batch: int = 32
    #: 一次上传超过这么多篇走批量队列（tasks/celery_app.py）：和别人零星的上传轮流入库
    ingest_bulk_threshold: int = 5
    #: 入库巡检间隔（秒）：API 进程定期把「停在入库中间状态、却没有任务持锁」的文档重新投递
    #: （worker 被杀后的恢复，document/runner.py recover_stalled）。0 = 关
    ingest_sweep_interval_s: float = 60.0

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
    #: 前端「查看链路」的地址模板，{trace_id} 会被替换；空 = 不显示链接
    trace_url_template: str | None = None

    @property
    def storage_configured(self) -> bool:
        return bool(self.oss_bucket)


@lru_cache
def get_settings() -> KnowledgeSettings:
    return KnowledgeSettings()
