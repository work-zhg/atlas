from __future__ import annotations

from functools import lru_cache
from typing import Literal

from atlas_appconfig import code_default, param
from atlas_servicekit import ServiceSettings
from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["KnowledgeSettings", "get_settings"]


def _alias(*names: str) -> AliasChoices:
    return AliasChoices(*names)


_CLIENT = r"^([^:\s]+:[^:\s]+)?$"


class KnowledgeSettings(ServiceSettings):
    config_name = "knowledge"
    model_config = SettingsConfigDict(env_prefix="ATLAS_KB_", populate_by_name=True)

    http_port: int = 8050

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
    #: 镜像里没预装的本地模型（如重排模型，约 1GB）下载到哪里，要可写。None = fastembed 的默认目录。
    #: 预装的模型不受它影响，总是先用镜像里的
    model_cache_dir: str | None = None
    #: 本地向量模型（ONNX）每次推理用几个线程。None = 机器的核数。worker 的入库是并行的
    #: （几篇文档 × 几组），每次推理都用满全部核会把整机吃满、拖慢在线检索，部署时给 worker 设小。
    #: ★ 跟着各 Deployment 的 CPU 规格走、api 和 worker 不一样，所以是部署配置
    embed_threads: int | None = None

    #: 关闭时零副作用：不装 TracerProvider，埋点退化成官方保证的 no-op
    otel_enabled: bool = False
    otel_endpoint: str = "http://127.0.0.1:4318"
    otel_service_name: str = "atlas-knowledge"
    #: 内容采集档位：off = 只记 id / 分数 / 排名；io = 加查询与最终结果正文；
    #: full = 再加各环节候选的正文。正文只写进 langfuse.observation.input/output
    #: （Collector 给 Jaeger 的那一路会删掉），默认 off
    otel_capture_content: Literal["off", "io", "full"] = "off"
    otel_content_max_chars: int = 32_768

    #: 默认向量模型（fastembed，本地 ONNX）。★ 与镜像里预下载的一致，跟着镜像改
    embedding_model: str = code_default("BAAI/bge-small-zh-v1.5")
    #: 重排模型（fastembed 交叉编码）。★ 不预装（约 1GB），首次使用时下载到 model_cache_dir
    rerank_model: str = code_default("BAAI/bge-reranker-base")

    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description=t("param.ucUrl"),
    )
    uc_app_code: str = param(
        "atlas",
        name="uc.app_code",
        restart=True,
        description=(t("param.appCode")),
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description=t("param.accessTtl"),
    )
    data_level_ttl_s: float = param(
        10.0,
        name="uc.data_level_ttl_s",
        restart=True,
        ge=0,
        description=(t("param.grantTtl")),
    )

    http_keep_alive_s: int = param(
        100,
        name="http.keep_alive_s",
        restart=True,
        ge=1,
        description=(t("param.keepAlive")),
    )

    model_platform_url: str = param(
        "",
        name="model.platform_url",
        restart=True,
        description=(t("param.platformUrl")),
    )
    model_gateway_url: str = param(
        "",
        name="model.gateway_url",
        restart=True,
        description=(t("param.gatewayUrl")),
    )
    chat_client: str = param(
        "",
        name="model.chat_client",
        pattern=_CLIENT,
        description=(t("param.chatClient")),
    )
    enrich_model: str = param(
        "",
        name="model.enrich_model",
        description=(t("param.enhanceModel")),
    )
    query_model: str = param(
        "",
        name="model.query_model",
        description=t("param.queryModel"),
    )
    embedding_client: str = param(
        "",
        name="model.embedding_client",
        pattern=_CLIENT,
        restart=True,
        description=t("param.embeddingClient"),
    )
    rerank_client: str = param(
        "",
        name="model.rerank_client",
        pattern=_CLIENT,
        restart=True,
        description=t("param.rerankClient"),
    )
    model_key_ttl_s: float = param(
        60.0,
        name="model.key_ttl_s",
        restart=True,
        ge=0,
        description=(t("param.keyTtl")),
    )
    remote_model_timeout_s: float = param(
        60.0,
        name="model.remote_timeout_s",
        restart=True,
        gt=0,
        description=t("param.remoteTimeout"),
    )
    llm_timeout_s: float = param(
        60.0,
        name="model.chat_timeout_s",
        gt=0,
        description=t("param.enhanceTimeout"),
    )
    chat_thinking_tokens: int = param(
        4096,
        name="model.chat_thinking_tokens",
        ge=0,
        description=(t("param.thinkingTokens")),
    )

    query_timeout_s: float = param(
        5.0,
        name="retrieval.query_timeout_s",
        gt=0,
        description=(t("param.queryTimeout")),
    )
    query_embedding_ttl_s: int = param(
        600,
        name="retrieval.query_embedding_ttl_s",
        ge=0,
        description=t("param.vectorTtl"),
    )
    trace_url_template: str = param(
        "",
        name="retrieval.trace_url_template",
        description=t("param.traceUrl"),
    )

    embedding_batch: int = param(
        32, name="ingest.embedding_batch", ge=1, description=t("param.embedBatch")
    )
    ingest_bulk_threshold: int = param(
        5,
        name="ingest.bulk_threshold",
        ge=1,
        description=t("param.bulkUpload"),
    )
    ingest_sweep_interval_s: float = param(
        60.0,
        name="ingest.sweep_interval_s",
        restart=True,
        ge=0,
        description=(t("param.sweepEvery")),
    )

    @property
    def storage_configured(self) -> bool:
        return bool(self.oss_bucket)

    def oss_login(self) -> tuple[str, str] | None:
        return self.login_pair("oss_access_key_id", "oss_access_key_secret")


@lru_cache
def get_settings() -> KnowledgeSettings:
    return KnowledgeSettings()
