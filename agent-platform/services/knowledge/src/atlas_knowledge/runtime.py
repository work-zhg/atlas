from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

import httpx
from atlas_redis import RedisConfig, RedisRuntime

from .access.permission import AccessControl
from .access.perms import DataPermissions
from .access.usercenter import UserCenterGateway
from .document.storage import FileStorage, make_storage
from .index.vdb import QdrantSearch, VectorFactory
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

_QDRANT_TIMEOUT_S = 30


class IngestionQueue(Protocol):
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
    chats: PlatformChats | None = None
    _llm: ChatModel | None = field(default=None, repr=False)
    _query_llm: ChatModel | None = field(default=None, repr=False)
    query_breaker: Breaker = field(default_factory=Breaker)
    service_keys: ServiceKeys | None = None
    user_center_gateway: UserCenterGateway | None = None
    data_permissions: DataPermissions | None = None
    capacity: KnowledgeCapacity | None = None
    enhance_results: EnhanceCache | None = None
    dataset_events: DatasetEvents | None = None
    redis_runtime: RedisRuntime | None = field(default=None, repr=False)

    @property
    def llm(self) -> ChatModel | None:
        if self._llm is not None or self.chats is None:
            return self._llm
        return self.chats.enrich()

    @llm.setter
    def llm(self, value: ChatModel | None) -> None:
        self._llm = value

    @property
    def query_llm(self) -> ChatModel | None:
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
        await self.vectors.aclose()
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
    vectors = _vectors(settings)
    if settings.model_platform_url:
        return _platform_runtime(settings, vectors, dispatcher)
    redis_rt = RedisRuntime(
        RedisConfig(url=settings.redis_url, service="knowledge", login=settings.redis_login)
    )
    return Runtime(
        settings=settings,
        registry=ModelHub(cache_dir=settings.model_cache_dir, threads=settings.embed_threads),
        vectors=vectors,
        redis=redis_rt.commands,
        dispatcher=dispatcher or CeleryIngestionQueue(),
        redis_runtime=redis_rt,
    )


def _vectors(settings: KnowledgeSettings) -> VectorFactory:
    from qdrant_client import AsyncQdrantClient

    key = settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None
    client = AsyncQdrantClient(url=settings.qdrant_url, api_key=key, timeout=_QDRANT_TIMEOUT_S)
    http = httpx.AsyncClient(
        base_url=client.http.client.host,
        headers={"api-key": key} if key else None,
        timeout=_QDRANT_TIMEOUT_S,
    )
    return VectorFactory(client, QdrantSearch(http))


def _platform_runtime(
    settings: KnowledgeSettings, vectors: VectorFactory, dispatcher: IngestionQueue | None
) -> Runtime:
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
        vectors=vectors,
        redis=redis_rt.commands,
        dispatcher=dispatcher or CeleryIngestionQueue(),
        chats=PlatformChats(gateway, keys, settings),
        service_keys=keys,
        redis_runtime=redis_rt,
    )
