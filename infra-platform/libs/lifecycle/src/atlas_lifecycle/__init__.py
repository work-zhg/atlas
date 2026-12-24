"""服务进程的起停（c4-model/infra-platform/code-lifecycle.html）：同一个服务跑几个副本、一个一个
滚动替换时，每个服务都要做对的几件事，各服务不再各写一份。

    SCHEMA = ServiceSchema(MIGRATIONS_DIR, embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA))

    SCHEMA.migrate(url)          # 迁移命令：整个过程拿着库级锁，几个副本同时跑也只有一个在迁移
    SCHEMA.require_current(url)  # serve 之前：库比代码旧就不启动

    drain = Drain()
    drain.mount(app)             # GET /healthz（进程活着）、/readyz（能不能接新请求）
    async with drain.running():  # 宿主 lifespan 里：接管 SIGTERM，先摘流、再停
        yield

    serve(app, host=…, port=…)   # uvicorn 的启动参数（停机等待有上限）

    background = Background()
    background.spawn(work(), name="累加花费")   # 响应发完还要做的小事
    await background.settle()                    # 停机时、关数据库和 Redis 之前
"""

from .background import Background
from .drain import PROBE_PATHS, Drain
from .schema import EmbeddedSchema, SchemaBehind, ServiceSchema
from .server import GRACEFUL_S, serve

__all__ = [
    "GRACEFUL_S",
    "PROBE_PATHS",
    "Background",
    "Drain",
    "EmbeddedSchema",
    "SchemaBehind",
    "ServiceSchema",
    "serve",
]
