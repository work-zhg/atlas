"""定时任务（atlas_jobs 实例任务）：到期自动轮换、待销毁到期就销毁、按保留期清理审计。

★ 每个副本都跑，不要分布式锁：改一把密钥先锁住它的行，锁住后再看一次到没到期；销毁用「状态仍是待销毁
  且已到期」做条件更新。两个副本同时跑，只有一个做成。
★ 一把密钥一个事务：一把出错不影响别的，下一轮再来。
"""

from __future__ import annotations

import logging

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams

from .audit import AuditAction, AuditLog, RequestMeta
from .audit.retention import RetentionPolicy
from .wiring import Kms

__all__ = ["AuditPurgeJob", "KeyRotationJob", "VersionDestroyJob"]

logger = logging.getLogger(__name__)


def _meta(kms: Kms, job: str) -> RequestMeta:
    return RequestMeta(request_id=f"job-{job}", instance=kms.settings.instance)


class KeyRotationJob(Job):
    type = "kms.key_rotation"
    description = "到期自动轮换：主版本满全平台统一的周期就生成新版本"

    def __init__(self, kms: Kms) -> None:
        self.kms = kms

    async def run(self) -> int:
        now = utcnow()
        async with self.kms.sessions() as s:
            due = await self.kms.lifecycle(s).due_for_rotation(now)
        done = 0
        # 逐个：每把密钥各自生成新材料、各自一个事务，一把失败不影响别的
        for key_uuid in due:
            try:
                async with self.kms.sessions() as s:
                    hit = await self.kms.lifecycle(s).rotate_if_due(key_uuid, now)
                    if hit is None:
                        continue
                    key, old, new = hit
                    AuditLog(s).record(
                        _meta(self.kms, "rotate"),
                        AuditAction.KEY_ROTATE,
                        key_uuid=key.key_uuid,
                        key_code=key.code,
                        version=new.version,
                        params={"by": "定时任务", "from": old, "to": new.version},
                        at=now,
                    )
                    await s.commit()
                    done += 1
                    logger.info("已自动轮换 %s：v%d → v%d", key.code, old, new.version)
            except Exception:
                logger.exception("自动轮换 %s 失败，下一轮再试", key_uuid)
        return done

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self.run()


class VersionDestroyJob(Job):
    type = "kms.version_destroy"
    description = "待销毁的版本到期就删材料（版本行留着）"

    def __init__(self, kms: Kms) -> None:
        self.kms = kms

    async def run(self) -> int:
        now = utcnow()
        async with self.kms.sessions() as s:
            due = await self.kms.lifecycle(s).due_for_destroy(now)
        done = 0
        # 逐个：每个版本各自一个事务，销毁和它的审计一起提交
        for key_uuid, version in due:
            try:
                async with self.kms.sessions() as s:
                    key = await self.kms.lifecycle(s).destroy_if_due(key_uuid, version, now)
                    if key is None:
                        continue
                    AuditLog(s).record(
                        _meta(self.kms, "destroy"),
                        AuditAction.DESTROY,
                        key_uuid=key.key_uuid,
                        key_code=key.code,
                        version=version,
                        params={"by": "定时任务"},
                        at=now,
                    )
                    await s.commit()
                    done += 1
                    logger.warning(
                        "已销毁 %s 的 v%d：用它加密、没换新的数据从此解不开", key.code, version
                    )
            except Exception:
                logger.exception("销毁 %s v%d 失败，下一轮再试", key_uuid, version)
        return done

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self.run()


class AuditPurgeJob(Job):
    type = "kms.audit_purge"
    description = "按保留期分批删审计记录"

    #: 一轮最多删几批，别的留给下一轮
    MAX_BATCHES = 50

    def __init__(self, kms: Kms) -> None:
        self.kms = kms

    async def run(self) -> int:
        before = RetentionPolicy(self.kms.settings.audit_retention_days).cutoff(utcnow())
        total = 0
        for _ in range(self.MAX_BATCHES):
            async with self.kms.sessions() as s:
                n = await AuditLog(s).purge(before)
                await s.commit()
            total += n
            if n == 0:
                break
        if total:
            logger.info("审计清理：删了 %d 条 %s 之前的记录", total, before.date())
        return total

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self.run()
