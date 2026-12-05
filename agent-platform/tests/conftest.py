"""pytest 全局夹具。

关键问题：get_engine() / get_sessionmaker() 是 lru_cache 的模块级单例，
而 pytest-asyncio 为每个测试函数新建 event loop。asyncpg 连接是绑定 loop 的，
于是第二个测试会复用第一个测试已关闭 loop 上的池化连接 → "Event loop is closed"，
表现为顺序相关的诡异失败（单跑通过、全量跑失败）。

对策：每个测试结束时在 loop 还活着的时候 dispose 引擎，并清掉缓存，
让下一个测试在自己的 loop 上重建。生产代码保持连接池不变。
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from uuid import UUID

import pytest
from atlas_agent.config import Settings, get_settings
from atlas_agent.db.session import get_engine, get_sessionmaker
from atlas_agent.redisx import get_redis_component
from atlas_kmsclient import KmsClient, LocalKms
from atlas_tenancy import TenantScope

from tests.fake_model_platform import FakeModelPlatform
from tests.fake_uc import TEST_TENANT, FakeUC

# MCP 网关的测试环境（进程内网关 + 上游 MCP 服务替身）：用到才起，见 tests/gateway_env.py
from tests.gateway_env import gateway, gateway_environment, upstream  # noqa: F401

# 运营接口：配上运营密钥的夹具，见 tests/ops_env.py
from tests.ops_env import ops_key  # noqa: F401

REPO_ROOT = Path(__file__).resolve().parents[2]  # agent-platform/tests → 仓库根

#: 仓库根 .env 里属于**对象存储**的那些键。
#: 其余键（database_url / redis_url）测试仍然要从 .env 读 ——
#: 那是"连哪台开发机"，不是"被测对象的配置"。
_OBJECT_STORAGE_KEYS = (
    "OSS_ENDPOINT",
    "OSS_BUCKET",
    "OSS_ROOT",
    "OSS_ACCESS_KEY_ID",
    "OSS_ACCESS_KEY_SECRET",
    "OSS_ADDRESSING_STYLE",
    "OSS_REGION",
)


@pytest.fixture(scope="session", autouse=True)
def _only_on_a_test_database() -> None:
    """★ 库名不以 _test 结尾就一条都不跑。

    这里的夹具会清表（clean_db 删掉全部会话、智能体、run……），而 DATABASE_URL 默认从 .env 读 ——
    那是开发库。靠「记得在命令行带上测试库」不够，开发库因此被清过不止一次。
    """
    from sqlalchemy.engine import make_url

    name = make_url(get_settings().database_url).database or ""
    if not name.endswith("_test"):
        pytest.exit(
            f"Agent 服务的测试会清表，必须连独立的测试库（库名以 _test 结尾），现在是 {name!r}。"
            "用环境变量 DATABASE_URL 指过去，例如 …/atlas_test",
            returncode=2,
        )


@pytest.fixture(scope="session", autouse=True)
def _localhost_is_never_proxied() -> Iterator[None]:
    """★ 测试里的一切连接都直连，不经开发机的代理。

    被测对象全在 127.0.0.1 上：bridge 的 WebSocket、假 adapter、本地
    Postgres / Redis。经代理出去一趟没有任何意义，而**代理会把它们全弄挂**。

    坑在于代理设置可以完全不在环境变量里。`urllib.request.getproxies()` 是

        getproxies_environment() or getproxies_macosx_sysconf()

    ——环境变量为空时它去读 **macOS 系统网络设置**。于是开发机配了全局 SOCKS
    代理之后，`websockets` 连 127.0.0.1 也会被拐进代理，报一句和 WebSocket
    毫无关系的「python-socks is required to use a SOCKS proxy」，
    而 `env | grep -i proxy` 是空的，线索到此为止。
    test_bridge.py 的 14 条曾经整体红着，原因就是这个。

    修法要顺着上面那个 `or`：先塞一个**环境变量**代理，让
    `proxy_bypass()` 走 `proxy_bypass_environment()` 分支（它只在
    `getproxies_environment()` 非空时才走），再用 no_proxy 把本机放行。
    只设 no_proxy 是不够的 —— 环境里没有代理变量时那个分支根本不会被选中。

    生产代码里对应的一条是 `HostClient` 的 `connect(..., proxy=None)`。
    """
    saved = {k: os.environ.get(k) for k in ("ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy")}
    # 一个指向黑洞的代理 —— 它存在的唯一目的是让 bypass 逻辑走环境变量分支。
    # 真被用上就说明 bypass 没生效，那时连接会立刻失败，而不是默默走代理。
    os.environ["ALL_PROXY"] = "http://127.0.0.1:1"
    # 小写的那份也要设：不少库（urllib 之外）只认小写
    os.environ["all_proxy"] = "http://127.0.0.1:1"  # noqa: SIM112
    os.environ["NO_PROXY"] = "127.0.0.1,localhost,::1"
    os.environ["no_proxy"] = "127.0.0.1,localhost,::1"
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


@pytest.fixture(scope="session", autouse=True)
def _object_storage_is_not_inherited_from_the_developer(tmp_path_factory) -> Iterator[None]:
    """★ 测试不继承开发机 .env 里的对象存储配置。

    踩过一次，而且是**沉默**地踩的：给 .env 配上真 GCS 之后，四条本来
    密闭的用例开始连公网 ——

      - `Settings()` 明明没给 bucket，却从 .env 拿到一个，
        于是"没配 bucket 就没有文件能力"这条断言反过来了；
      - moto 的 `mock_aws()` 被 .env 里的 `oss_endpoint` 绕开，用例名写着
        内存桶，实际打的是真桶。

    两种都不是产品 bug，是**测试读了不该读的东西**；而且方向很坏 ——
    CI 上没有 .env，所以它只在开发机上挂，或者更糟：只在开发机上悄悄地
    对着真桶跑绿。

    对策是按键过滤，而不是整个关掉 env_file：DB 与 Redis 的地址仍得从
    .env 来。要对着真 GCS 跑的用例显式传 `_env_file` 自己读回来
    （见 tests/test_oss_gcs.py）。
    """
    filtered = tmp_path_factory.mktemp("env") / "env-without-object-storage"
    source = REPO_ROOT / ".env"
    lines = source.read_text(encoding="utf-8").splitlines() if source.exists() else []
    filtered.write_text(
        "\n".join(
            line
            for line in lines
            if line.strip().split("=", 1)[0].strip().upper() not in _OBJECT_STORAGE_KEYS
        ),
        encoding="utf-8",
    )

    saved = {key: os.environ.pop(key, None) for key in _OBJECT_STORAGE_KEYS}
    Settings.model_config["env_file"] = filtered
    get_settings.cache_clear()
    try:
        yield
    finally:
        Settings.model_config["env_file"] = source
        for key, value in saved.items():
            if value is not None:
                os.environ[key] = value
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _in_test_tenant() -> Iterator[None]:
    """测试代码默认在测试租户里：直接调服务、直接查库的用例不用一个个进入租户。

    ★ 应用的 lifespan 和每个请求都会先清掉它（TenantScope.isolated）：请求按用户中心替身给的
      租户进入，后台任务按数据所属的租户进入 —— 漏设租户的后台路径照样会报错，不会被这里掩盖。
    """
    with TenantScope.enter(UUID(TEST_TENANT)):
        yield


@pytest.fixture(autouse=True)
def fake_user_center(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeUC]:
    """没有免鉴权模式（dev 模式已删）：每个 create_app() 都接一个用户中心替身。

    没登记过的用户什么都能做 —— 大多数测试只要请求带上 AS_USER（X-Uid）。测权限的用例
    用返回的替身 add() 登记具体的人，或自己给 app.state.uc 换一个。
    """
    import httpx
    from atlas_agent import main
    from atlas_agent.auth.service import data_level_cache, snapshot_cache
    from atlas_agent.auth.uc import UCClient

    fake = FakeUC()
    monkeypatch.setattr(
        main,
        "UCClient",
        lambda settings: UCClient(settings, transport=httpx.MockTransport(fake.handler)),
    )
    # 授权快照是进程级缓存：上一个用例的替身给的快照不能漏到这一个
    snapshot_cache.clear()
    data_level_cache.clear()
    yield fake
    snapshot_cache.clear()
    data_level_cache.clear()


#: 进程内的 KMS（客户端库的 LocalKms）：材料全程共用，明文缓存每个用例一份
LOCAL_KMS = LocalKms()


@pytest.fixture(autouse=True)
def local_kms(monkeypatch: pytest.MonkeyPatch) -> LocalKms:
    """沙箱令牌交 KMS 加解密（atlas_agent/kms.py）：测试里换成 LocalKms，不连 KMS。"""
    from atlas_agent import kms

    client = KmsClient(LOCAL_KMS)
    monkeypatch.setattr(kms, "get_kms", lambda: client)
    return LOCAL_KMS


@pytest.fixture(autouse=True)
def fake_model_platform() -> Iterator[FakeModelPlatform]:
    """模型只经模型管理平台取 Key：接一个平台替身，任何智能体的 Key 都可用、分配了常用的模型。

    测平台本身的用例在自己的夹具里换 ModelPlatformClient.transport。
    """
    import httpx
    from atlas_agent.providers.llm.model_platform import (
        ModelPlatformClient,
        reset_model_platform_cache,
    )
    from atlas_agent.services.service_models import reset_service_model_cache

    fake = FakeModelPlatform()
    reset_model_platform_cache()
    reset_service_model_cache()
    ModelPlatformClient.transport = httpx.MockTransport(fake.handle)
    yield fake
    ModelPlatformClient.transport = None
    reset_model_platform_cache()
    reset_service_model_cache()


@pytest.fixture(autouse=True)
async def _reset_db_singletons() -> AsyncIterator[None]:
    """数据库引擎和 Redis 的共享连接池（redisx.RedisComponent）都是进程级单例、连接绑定 loop：
    每个用例结束时在 loop 还活着的时候关掉，下一个用例在自己的 loop 上重建。"""
    yield
    engine = get_engine()
    await engine.dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    await get_redis_component().aclose()
    get_redis_component.cache_clear()


#: 测试会写的表，按删除顺序。model_catalog 这类迁移种子不在里面。
_TEST_DATA_TABLES = (
    "run_event",
    "run_state",
    "run_file",
    "approval",
    "message",
    "run",
    "thread_memory",
    "thread_context",
    "cli_session",
    "memory_backfill",
    "skill_usage_daily",
    # 沙箱基座：实例登记和生命周期日志（模板是迁移种子，保留）
    "sandbox_instance",
    "sandbox_event",
    # 沙箱通用供给：按人的账户、名下的沙箱、绑定
    "sandbox_binding",
    "user_sandbox",
    "sandbox_account",
    # 本机 CLI：配对的设备
    "device",
    # 沙箱浏览器：登录态、浏览器宿主
    "browser_login",
    "browser_host",
    # 凭据：SSH 密钥、操作记录、下发记录（一个主体一台主机一把，留下来会挡住后面的测试）
    "credential_repo_key",
    "credential_usage",
    "credential_event",
    "credential_slot",
    "credential_owner_setting",
    "credential_host_trust",
    "credential",
    # 容量：租户份额、每人存储用量（份额留下来会挡住后面的测试）
    "tenant_capacity",
    "storage_usage",
    # 平台服务用哪个模型（判断器、会话标题）：留下来会让后面的测试去调别的模型
    "service_model",
    "thread",
    "agent_version",
    "agent",
)


@pytest.fixture
async def clean_db() -> AsyncIterator[None]:
    """清掉测试造的数据，保留迁移种子（model_catalog 等）。

    ★ 表间不建外键，删会话不会级联带走 run、消息和事件，所以逐张表删。
      留下的 run 会串到别的测试里：卡在 running 的子 run 占着全局的
      子智能体并发名额，后面派子智能体的测试全被准入拦下。
    """
    from sqlalchemy import text

    async def _wipe() -> None:
        async with get_sessionmaker()() as session:
            for table in _TEST_DATA_TABLES:
                await session.execute(text(f"DELETE FROM {table}"))
            await session.commit()

    await _wipe()
    yield
    await _wipe()
