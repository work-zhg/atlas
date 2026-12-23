"""进程级依赖：模型、向量库、Redis、对象存储、任务投递。api 与 worker 各建一份。

测试用 Runtime(...) 直接注入假实现（内存 Qdrant、假向量模型、内联投递）。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from atlas_redis import RedisConfig, RedisRuntime

from .access.permission import AccessControl
from .access.perms import DataPermissions
from .access.usercenter import UserCenterGateway
from .document.storage import FileStorage, make_storage
from .index.vdb import VectorFactory
from .models.embedding import ModelHub
from .models.llm import Breaker, ChatModel
from .models.model_platform import PlatformChats, PlatformKeyAuth, ServiceKeys, parse_client
from .settings import KnowledgeSettings

if TYPE_CHECKING:
    from atlas_appconfig import AppConfig

    from .dataset.events import DatasetEvents
    from .ops.capacity import KnowledgeCapacity
    from .segment.enhance_cache import EnhanceCache

__all__ = ["IngestionQueue", "Runtime", "build_runtime"]

logger = logging.getLogger(__name__)


class IngestionQueue(Protocol):
    """异步任务投递。生产是 Celery；测试记下来或内联执行。

    ★ 入库一个文档一条消息：分散到各个 worker，Pod 被杀时只有正在跑的那一个停在中间状态
      （由巡检续上），不会有整批还没轮到的文档永远停在 waiting。
    ★ bulk：大批量导入、重建索引走另一个队列（tasks/celery_app.py），别人传一两篇不用排在后面。
    """

    def indexing(self, document_uuid: str, *, bulk: bool = False) -> None: ...

    def rebuild_index(self, version_uuid: str) -> None: ...


class CeleryIngestionQueue:
    def indexing(self, document_uuid: str, *, bulk: bool = False) -> None:
        from .tasks.celery_app import BULK_QUEUE, DEFAULT_QUEUE
        from .tasks.indexing import indexing_task

        indexing_task.apply_async((document_uuid,), queue=BULK_QUEUE if bulk else DEFAULT_QUEUE)

    def rebuild_index(self, version_uuid: str) -> None:
        from .tasks.celery_app import BULK_QUEUE
        from .tasks.indexing import rebuild_index_task

        rebuild_index_task.apply_async((version_uuid,), queue=BULK_QUEUE)


@dataclass
class Runtime:
    settings: KnowledgeSettings
    registry: ModelHub
    vectors: VectorFactory
    redis: Any
    dispatcher: IngestionQueue
    storage_factory: Callable[[], FileStorage] | None = None
    _storage: FileStorage | None = field(default=None, repr=False)
    #: 经模型平台时的对话模型：按当前的系统参数取（改了模型几秒内生效）。None = 没接平台
    chats: PlatformChats | None = None
    #: 测试直接给的 LLM（rt.llm = …），优先于 chats
    _llm: ChatModel | None = field(default=None, repr=False)
    _query_llm: ChatModel | None = field(default=None, repr=False)
    #: 查询理解的熔断：模型连续失败后一段时间内不再调用（进程内）
    query_breaker: Breaker = field(default_factory=Breaker)
    #: 经模型管理平台时取服务级客户端 Key（建库时可选的远程嵌入、重排模型 = Key 的可用模型）。
    #: None = 没接平台
    service_keys: ServiceKeys | None = None
    #: 调用户中心的唯一客户端（授权快照、数据权限、用户姓名）。None = 按 settings 建
    user_center_gateway: UserCenterGateway | None = None
    #: 库级权限。None = 用户中心数据权限（就是 user_center）；测试里换成内存实现
    data_permissions: DataPermissions | None = None
    #: 知识库文件的存储份额（ops/capacity.py）。None = 按库建
    capacity: KnowledgeCapacity | None = None
    #: 入库增强的结果缓存（segment/enhance_cache.py，在知识库的库里）。None = 按库建
    enhance_results: EnhanceCache | None = None
    #: 知识库的生命周期事件与订阅方。None = 按 wiring.py 建
    dataset_events: DatasetEvents | None = None
    #: 进程级 Redis 中间件运行时（负责关闭底层连接池；测试传入假 redis 时为 None）
    redis_runtime: RedisRuntime | None = field(default=None, repr=False)

    @property
    def llm(self) -> ChatModel | None:
        """上下文补全、表格摘要、查询理解用的 LLM。None = 没配，相关增强降级为不做。"""
        if self._llm is not None or self.chats is None:
            return self._llm
        return self.chats.enrich()

    @llm.setter
    def llm(self, value: ChatModel | None) -> None:
        self._llm = value

    @property
    def query_llm(self) -> ChatModel | None:
        """查询理解单独用的 LLM（不重试、超时短，可配单独的模型）。None = 和 llm 共用。"""
        if self._query_llm is not None or self.chats is None:
            return self._query_llm
        return self.chats.query()

    @query_llm.setter
    def query_llm(self, value: ChatModel | None) -> None:
        self._query_llm = value

    @property
    def events(self) -> DatasetEvents:
        if self.dataset_events is None:
            from .wiring import dataset_events

            self.dataset_events = dataset_events()
        return self.dataset_events

    @property
    def enhance_cache(self) -> EnhanceCache:
        if self.enhance_results is None:
            from .db.session import get_sessionmaker
            from .segment.enhance_cache import DbEnhanceCache

            self.enhance_results = DbEnhanceCache(get_sessionmaker())
        return self.enhance_results

    @property
    def storage_capacity(self) -> KnowledgeCapacity:
        if self.capacity is None:
            from .db.session import get_sessionmaker
            from .ops.capacity import KnowledgeCapacity

            self.capacity = KnowledgeCapacity(get_sessionmaker())
        return self.capacity

    @property
    def config(self) -> AppConfig:
        """系统参数（应用配置库；本服务的 key 都登记在 ops/capacity.py 的 CONFIG_KEYS）。"""
        return self.storage_capacity.config

    @property
    def user_center(self) -> UserCenterGateway:
        if self.user_center_gateway is None:
            self.user_center_gateway = UserCenterGateway(
                self.settings.uc_base_url,
                snapshot_ttl_s=self.settings.authz_ttl_s,
                data_level_ttl_s=self.settings.data_level_ttl_s,
            )
        return self.user_center_gateway

    @property
    def access(self) -> AccessControl:
        """库级权限的入口。"""
        return AccessControl(self.perms)

    @property
    def perms(self) -> DataPermissions:
        if self.data_permissions is None:
            self.data_permissions = self.user_center
        return self.data_permissions

    @property
    def storage(self) -> FileStorage:
        if self._storage is None:
            factory = self.storage_factory or (lambda: make_storage(self.settings))
            self._storage = factory()
        return self._storage

    async def aclose(self) -> None:
        if self.redis_runtime is not None:
            await self.redis_runtime.aclose()
        elif self.redis is not None and hasattr(self.redis, "aclose"):
            await self.redis.aclose()
        client = getattr(self.vectors, "_client", None)
        if client is not None:
            await client.close()
        for llm in (self._llm, self._query_llm):
            if llm is not None and hasattr(llm, "aclose"):
                await llm.aclose()
        if self.chats is not None:
            await self.chats.aclose()
        if self.service_keys is not None:
            self.service_keys.close()
        if self.user_center_gateway is not None:
            await self.user_center_gateway.aclose()


def build_runtime(
    settings: KnowledgeSettings, *, dispatcher: IngestionQueue | None = None
) -> Runtime:
    from qdrant_client import AsyncQdrantClient

    qdrant = AsyncQdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None,
        timeout=30,
    )
    if settings.model_platform_url:
        return _platform_runtime(settings, qdrant, dispatcher)
    # 没接模型平台（本机开发）：只有镜像里的本地模型；没有对话模型，增强和查询理解降级为不做。
    # ★ 远程模型一律经模型平台，本服务不持有供应商 Key
    redis_rt = RedisRuntime(
        RedisConfig(url=settings.redis_url, service="knowledge", login=settings.redis_login)
    )
    return Runtime(
        settings=settings,
        registry=ModelHub(cache_dir=settings.model_cache_dir, threads=settings.embed_threads),
        vectors=VectorFactory(qdrant),
        redis=redis_rt.commands,
        dispatcher=dispatcher or CeleryIngestionQueue(),
        redis_runtime=redis_rt,
    )


def _platform_runtime(
    settings: KnowledgeSettings, qdrant: Any, dispatcher: IngestionQueue | None
) -> Runtime:
    """经模型平台（agent-platform/doc/design/model-gateway-design.html）：各用途带着平台上
    事先建好的服务级客户端 Key 调模型网关的 OpenAI 格式入口。不持有供应商 Key。

    哪项没配客户端 Key，哪项就不可用（LLM 增强降级为不做；远程嵌入、重排不出现在建库选项里）。
    """
    if not settings.model_gateway_url:
        raise ValueError("经模型平台时要配模型网关地址（系统参数 model.gateway_url）")
    gateway = settings.model_gateway_url.rstrip("/")
    keys = ServiceKeys(
        str(settings.model_platform_url),
        app_code=settings.uc_app_code,
        ttl_s=settings.model_key_ttl_s,
    )

    def remote(spec: str | None) -> dict[str, Any]:
        client = parse_client(spec)
        if client is None:
            return {}
        return {
            "base_url": f"{gateway}/v1",
            "api_key": None,
            "timeout_s": settings.remote_model_timeout_s,
            "auth": PlatformKeyAuth(keys, client),
        }

    redis_rt = RedisRuntime(
        RedisConfig(url=settings.redis_url, service="knowledge", login=settings.redis_login)
    )
    return Runtime(
        settings=settings,
        registry=ModelHub(
            cache_dir=settings.model_cache_dir,
            threads=settings.embed_threads,
            remote={
                "embedding": remote(settings.embedding_client),
                "rerank": remote(settings.rerank_client),
            },
        ),
        vectors=VectorFactory(qdrant),
        redis=redis_rt.commands,
        dispatcher=dispatcher or CeleryIngestionQueue(),
        chats=PlatformChats(gateway, keys, settings),
        service_keys=keys,
        redis_runtime=redis_rt,
    )
