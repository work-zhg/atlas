from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = ["BENCH_DIR", "REPO_ROOT", "BenchSettings", "get_settings"]


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


REPO_ROOT = _repo_root()
BENCH_DIR = Path(__file__).resolve().parents[2]


class BenchSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_BENCH_",
        env_file=REPO_ROOT / ".env",
        extra="ignore",
        populate_by_name=True,
    )

    atlas_kb_url: str = "http://127.0.0.1:18050"
    atlas_api_url: str = "http://127.0.0.1:18000"
    uid: str | None = None
    tenant_id: str | None = None

    def identity_headers(self) -> dict[str, str]:
        if not self.uid:
            raise SystemExit(
                "缺少评测身份：设置 ATLAS_BENCH_UID（用户中心里的评测用户 atlas-bench 的 id）"
            )
        h = {"X-Uid": self.uid, "X-Caller-App": "bench"}
        if self.tenant_id:
            h["X-Tenant-Id"] = self.tenant_id
        return h

    k8s_server_namespace: str = "atlas-system"
    k8s_server_deployment: str = "atlas-server"
    k8s_sandbox_namespace: str = "atlas-sbx"
    k8s_cli_namespace: str = "atlas-cli"
    k8s_sandbox_container: str = "sandbox"
    k8s_opensandbox_namespace: str = "opensandbox-system"
    k8s_lifecycle_deployment: str = "opensandbox-sbx"
    k8s_db_namespace: str = "atlas-infra"
    k8s_db_target: str = "statefulset/postgres"
    db_user: str = "atlas"
    db_name: str = "atlas"
    ssh_target: str = "root@192.168.0.112"

    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ATLAS_BENCH_LLM_API_KEY", "MEMORY_LLM_API_KEY"),
    )
    llm_timeout_s: float = 300.0

    datasets_dirs: list[Path] = [
        BENCH_DIR / "datasets",
        REPO_ROOT / "var" / "bench" / "datasets",
    ]
    runs_dir: Path = REPO_ROOT / "var" / "bench" / "runs"
    cache_path: Path = REPO_ROOT / "var" / "bench" / "cache.sqlite"


@lru_cache
def get_settings() -> BenchSettings:
    return BenchSettings()
