from __future__ import annotations

from atlas_redis import FreshLogin

from ..settings import KnowledgeSettings, get_settings

__all__ = ["BrokerLogin", "broker_url"]


class BrokerLogin(FreshLogin):
    def __init__(self) -> None:
        super().__init__(get_settings().redis_login)


def broker_url(settings: KnowledgeSettings) -> str:
    url = settings.celery_broker_url or settings.redis_url
    if settings.redis_login() is None:
        return url
    joiner = "&" if "?" in url else "?"
    return f"{url}{joiner}credential_provider={__name__}.{BrokerLogin.__name__}"
