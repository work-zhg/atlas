"""Atlas 的库：自己的表，加上嵌在同一个库里的公共库的表（应用配置、运营接口）。

python -m atlas_agent migrate     迁移（拿着库级锁，几个地方同时跑也只有一个在迁移）
python -m atlas_agent serve       只检查：库比代码旧就不启动
"""

from __future__ import annotations

from pathlib import Path

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from sqlalchemy.ext.asyncio import AsyncEngine

from ..config_carryover import carry_over

__all__ = ["SCHEMA", "carry_over_params"]


def _scripts() -> Path:
    """迁移脚本在包外：源码里是 services/agent/migrations，镜像里在工作目录 /app/server 下。"""
    source = Path(__file__).resolve().parents[3] / "migrations"
    return source if source.is_dir() else Path.cwd() / "migrations"


SCHEMA = ServiceSchema(_scripts(), embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA))


async def carry_over_params(engine: AsyncEngine) -> None:
    """迁移完接着做（还拿着迁移的锁）：多租户换了名的几个运行期配置，旧值搬到新键（幂等）。"""
    async with engine.begin() as conn:
        await conn.run_sync(carry_over)
