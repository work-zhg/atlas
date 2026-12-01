"""KMS 的设置（环境变量前缀 ATLAS_KMS_）。

★ 根密钥不在这里：它是 K8s Secret 挂进来的只读文件（root_keys_file），不放环境变量 —— 环境变量会被
  子进程继承、出现在进程信息里，排错时也容易被打印出来（c4-model/kms/code-material.html）。
★ 轮换周期、审计保留期全平台统一，不按密钥设。
"""

from __future__ import annotations

import os
import socket
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = ["KmsSettings", "get_settings"]


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


class KmsSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ATLAS_KMS_", env_file=_REPO_ENV, extra="ignore")

    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_kms"
    cors_origins: list[str] = []

    # ── 根密钥（密钥材料领域）────────────────────────────────────────
    #: 一行一把：<编号>=<32 字节的 base64>，第一把是当前的（包新材料），其余只用来解旧的
    root_keys_file: str = "/var/run/kms/root-keys"
    #: 给页面看的来源说明
    root_keys_source: str = "K8s Secret atlas-kms-root"

    # ── 密钥与版本 ──────────────────────────────────────────────────
    #: 自动轮换的周期（天）：主版本满这么久由定时任务生成新版本
    rotation_days: int = 365
    #: 计划销毁时可选的等待天数
    destroy_min_days: int = 7
    destroy_max_days: int = 30

    # ── 加解密 ─────────────────────────────────────────────────────
    #: KMS 直接加解密的明文上限；超过的用数据密钥在应用本地加密
    max_plaintext: int = 32 * 1024

    # ── 审计 ──────────────────────────────────────────────────────
    audit_retention_days: int = 180

    # ── 管理员（访问控制）：用户中心的授权快照 ─────────────────────────
    uc_base_url: str = "http://127.0.0.1:8030"
    #: KMS 在用户中心的应用编码（「仅系统租户」的应用；调开放接口时 X-Caller-App 写它）
    uc_app_code: str = "kms"
    #: 「密钥」的数据编码：按单把密钥（数据 id = key_uuid）或「全部密钥」授只读、读写、Owner
    uc_data_code: str = "KmsKey"
    #: 看审计的操作码
    audit_operation: str = "kms:audit"
    #: 授权快照缓存多久：收回管理员权限最长这么久生效
    authz_cache_s: float = 30.0
    uc_timeout_s: float = 10.0

    # ── 定时任务（每个副本都跑，靠条件更新只做一次）────────────────────
    rotate_interval_s: float = 3600.0
    destroy_interval_s: float = 3600.0
    purge_interval_s: float = 3600.0

    #: 审计里记「哪个副本处理的」：K8s 里是 Pod 名
    instance: str = os.environ.get("HOSTNAME") or socket.gethostname()


@lru_cache
def get_settings() -> KmsSettings:
    return KmsSettings()
