from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import httpx
from atlas_appconfig import AppConfig
from atlas_jobs import JobScheduler
from atlas_lifecycle import Background
from atlas_objectstore import make_s3_client
from atlas_redis import RedisClient, RedisConfig, RedisRuntime, SharedSlots
from atlas_servicekit import Sessions
from sqlalchemy.ext.asyncio import AsyncSession

from .access import AccessControl, UserCenterGateway
from .changes import Authors, ChangeService, CleanStagedJob, Saver
from .content import ContentService, ContentStore, S3ContentStore
from .conversations import ConversationService
from .db.redis_keys import RedisKeys
from .db.session import get_sessionmaker
from .locks import Locks
from .members import CheckGitJob, MemberService, PollRostersJob, RetryFailedJob, RoleSyncer
from .params import CONFIG_KEYS, Limits, LimitSource
from .preview import Converter, PreviewService
from .projects import CreationJob, ProjectCreation, ProjectService, PushRules
from .repo import CoderepoClient, RepoHost
from .search import IndexRepository, IndexUpdater, PollHeadsJob, SearchService, UpdateIndexJob
from .settings import WikiSettings

__all__ = ["Wiki"]


async def head_moved(session: AsyncSession, project_uuid: UUID, commit: str) -> None:
    await IndexRepository(session).want(project_uuid, commit)


@dataclass
class Wiki:
    settings: WikiSettings
    sessions: Sessions
    redis_rt: RedisRuntime | None
    locks: Locks
    uc: UserCenterGateway
    access: AccessControl
    host: RepoHost
    store: ContentStore
    content: ContentService
    converter: Converter
    preview: PreviewService
    syncer: RoleSyncer
    members: MemberService
    creation: ProjectCreation
    updater: IndexUpdater
    authors: Authors
    limits: LimitSource
    config: AppConfig
    jobs: JobScheduler
    background: Background

    @classmethod
    def build(
        cls,
        settings: WikiSettings,
        *,
        sessions: Sessions | None = None,
        uc_transport: httpx.AsyncBaseTransport | None = None,
        converter_transport: httpx.AsyncBaseTransport | None = None,
        host: RepoHost | None = None,
        store: ContentStore | None = None,
        redis: RedisClient | None = None,
        limits: Limits | None = None,
    ) -> Wiki:
        sessions = sessions or get_sessionmaker()
        redis_rt: RedisRuntime | None = None
        if redis is None:
            redis_rt = RedisRuntime(
                RedisConfig(
                    url=settings.redis_url,
                    service=settings.redis_service,
                    login=settings.redis_login,
                )
            )
            redis = redis_rt.commands
        keys = RedisKeys(settings.redis_service)
        locks = Locks(redis, keys.locks)
        config = AppConfig(sessions, CONFIG_KEYS)
        source = LimitSource(config, fixed=limits)
        background = Background()
        uc = UserCenterGateway(
            settings.uc_base_url,
            app_code=settings.uc_app_code,
            data_code=settings.uc_data_code,
            timeout=settings.uc_timeout_s,
            transport=uc_transport,
        )
        host = host or CoderepoClient(
            settings.coderepo_url,
            caller=settings.uc_app_code,
            timeout=settings.coderepo_timeout_s,
        )
        store = store or S3ContentStore(
            make_s3_client(
                login=settings.oss_login,
                endpoint=settings.oss_endpoint,
                region=settings.oss_region,
                addressing_style=settings.oss_addressing_style,
            ),
            settings.oss_bucket,
        )
        content = ContentService(host, store, locks, source)
        converter = Converter(
            settings.converter_url, SharedSlots(redis, keys.slots), transport=converter_transport
        )
        preview = PreviewService(content, converter, locks, source, background)
        syncer = RoleSyncer(sessions, uc, host, locks)
        members = MemberService(sessions, uc, host, syncer)
        return cls(
            settings=settings,
            sessions=sessions,
            redis_rt=redis_rt,
            locks=locks,
            uc=uc,
            access=AccessControl(
                uc, ttl_s=settings.authz_ttl_s, create_operation=settings.create_operation
            ),
            host=host,
            store=store,
            content=content,
            converter=converter,
            preview=preview,
            syncer=syncer,
            members=members,
            creation=ProjectCreation(
                sessions, host, uc, members, locks, head_moved, mail_domain=settings.mail_domain
            ),
            updater=IndexUpdater(sessions, content, preview, source),
            authors=Authors(uc, settings.mail_domain),
            limits=source,
            config=config,
            jobs=JobScheduler(),
            background=background,
        )

    def register_jobs(self) -> None:
        for job, every in (
            (CreationJob(self.sessions, self.creation), 30.0),
            (UpdateIndexJob(self.sessions, self.updater), 5.0),
            (RetryFailedJob(self.sessions, self.syncer), 60.0),
            (PollRostersJob(self.sessions, self.uc, self.syncer), 60.0),
            (self.check_git(), 300.0),
            (PollHeadsJob(self.sessions, self.host), 300.0),
            (CleanStagedJob(self.sessions, self.store), 86400.0),
        ):
            self.jobs.register(job, scope="instance", every=every, jitter=every / 10)

    def check_git(self) -> CheckGitJob:
        rules = PushRules(self.sessions, self.host)
        return CheckGitJob(self.sessions, self.syncer.check, rules.refresh)

    async def aclose(self) -> None:
        await self.jobs.stop()
        await self.background.settle()
        await self.converter.aclose()
        await self.host.aclose()
        await self.uc.aclose()
        if self.redis_rt is not None:
            await self.redis_rt.aclose()

    def projects(self, session: AsyncSession) -> ProjectService:
        return ProjectService(
            session,
            self.access,
            self.members,
            self.host,
            self.content,
            self.creation,
            head_moved,
            self.background,
        )

    def search(self, session: AsyncSession) -> SearchService:
        return SearchService(session, self.access, self.updater, self.background)

    def changes(self, session: AsyncSession) -> ChangeService:
        search = self.search(session)
        saver = Saver(session, self.projects(session), self.host, search, self.authors, self.locks)
        return ChangeService(self.content, self.host, search, self.limits, saver)

    def conversations(self, session: AsyncSession) -> ConversationService:
        return ConversationService(session, self.access, self.host, self.changes(session))
