"""任务队列（Celery）用哪个账号连 Redis：和别的 Redis 连接一样，每次新建连接时现读挂载的文件。

★ 账号口令不写进 broker 地址：写进去就在进程启动时定死了，换口令以后 worker 会连不上；
  Celery 还会把地址打进日志。
"""

from __future__ import annotations

from atlas_redis import FreshLogin

from ..settings import KnowledgeSettings, get_settings

__all__ = ["BrokerLogin", "broker_url"]


class BrokerLogin(FreshLogin):
    """Celery 按类名找到它，不带参数地建。"""

    def __init__(self) -> None:
        super().__init__(get_settings().redis_login)


def broker_url(settings: KnowledgeSettings) -> str:
    url = settings.celery_broker_url or settings.redis_url
    if settings.redis_login() is None:  # 本机开发：地址里写了什么就用什么
        return url
    joiner = "&" if "?" in url else "?"
    return f"{url}{joiner}credential_provider={__name__}.{BrokerLogin.__name__}"
