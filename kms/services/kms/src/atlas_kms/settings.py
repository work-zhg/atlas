"""KMS 的设置（环境变量前缀 ATLAS_KMS_），分三类（atlas_appconfig/live.py）：

部署配置   运维管的、和安全有关的：连自己的库、根密钥文件的位置、本副本的名字。
           来自配置文件 / K8s Secret
代码里定的 在用户中心登记的编码（数据编码、看审计的操作码），跟着代码改
系统参数   其余（param 字段）：用户中心的地址、轮换周期、销毁等待天数、审计保留期……值在应用配置里，
           KMS 管理台「系统参数」改（「全部密钥」Owner 才能改），几秒内生效。★ 不从环境变量读；
           部署时的初始值见 deploy/local/params/kms.json

★ 根密钥不在这里：它是 K8s Secret 挂进来的只读文件（root_keys_file），不放环境变量 —— 环境变量会被
  子进程继承、出现在进程信息里，排错时也容易被打印出来（c4-model/kms/code-material.html）。
★ 轮换周期、审计保留期全平台统一，不按密钥设。
"""

from __future__ import annotations

import os
import socket
from functools import lru_cache
from pathlib import Path

from atlas_appconfig import AppSettings, code_default, param
from pydantic import Field
from pydantic_settings import SettingsConfigDict

__all__ = ["KmsSettings", "get_settings"]


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


class KmsSettings(AppSettings):
    config_name = "kms"
    model_config = SettingsConfigDict(env_prefix="ATLAS_KMS_", env_file=_REPO_ENV, extra="ignore")

    # ══════════════════════════════════════════ 部署配置

    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_kms"
    cors_origins: list[str] = Field(default_factory=list)

    # ── 根密钥（密钥材料领域）────────────────────────────────────────
    #: 一行一把：<编号>=<32 字节的 base64>，第一把是当前的（包新材料），其余只用来解旧的
    root_keys_file: str = "/var/run/kms/root-keys"
    #: 给页面看的来源说明
    root_keys_source: str = "K8s Secret atlas-kms-root"
    #: 审计里记「哪个副本处理的」：K8s 里是 Pod 名
    instance: str = os.environ.get("HOSTNAME") or socket.gethostname()

    # ══════════════════════════════════════════ 代码里定的（不从环境变量读）

    #: 「密钥」的数据编码：按单把密钥（数据 id = key_uuid）或「全部密钥」授只读、读写、Owner
    uc_data_code: str = code_default("KmsKey")
    #: 看审计的操作码
    audit_operation: str = code_default("kms:audit")

    # ══════════════════════════════════════════ 系统参数（应用配置）

    # ── 密钥与版本
    rotation_days: int = param(
        365,
        name="key.rotation_days",
        ge=1,
        description="自动轮换的周期（天）：主版本满这么久，定时任务生成新版本。全平台统一，不按密钥设",
    )
    destroy_min_days: int = param(
        7, name="key.destroy_min_days", ge=1, description="计划销毁版本时最少等几天"
    )
    destroy_max_days: int = param(
        30, name="key.destroy_max_days", ge=1, description="计划销毁版本时最多等几天"
    )

    # ── 加解密
    max_plaintext: int = param(
        32 * 1024,
        name="crypto.max_plaintext",
        ge=1,
        description="KMS 直接加解密的明文上限（字节）；超过的用数据密钥在应用本地加密",
    )

    # ── 审计
    audit_retention_days: int = param(
        180, name="audit.retention_days", ge=1, description="审计记录保留多少天"
    )

    # ── 管理员（访问控制）：用户中心的授权快照
    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description="用户中心的地址（管理员的授权快照）",
    )
    uc_app_code: str = param(
        "kms",
        name="uc.app_code",
        restart=True,
        description="KMS 在用户中心的应用编码（仅系统租户的应用）：调开放接口时 X-Caller-App 写它",
    )
    authz_cache_s: float = param(
        30.0,
        name="uc.authz_cache_s",
        restart=True,
        ge=0,
        description="管理员的授权快照缓存多久（秒）：收回管理员权限最长这么久生效",
    )
    uc_timeout_s: float = param(
        10.0, name="uc.timeout_s", restart=True, gt=0, description="调用户中心的超时（秒）"
    )

    # ── 定时任务（每个副本都跑，靠条件更新只做一次）
    rotate_interval_s: float = param(
        3600.0,
        name="jobs.rotate_interval_s",
        restart=True,
        gt=0,
        description="多久（秒）检查一次该轮换的密钥",
    )
    destroy_interval_s: float = param(
        3600.0,
        name="jobs.destroy_interval_s",
        restart=True,
        gt=0,
        description="多久（秒）检查一次到期该销毁的版本",
    )
    purge_interval_s: float = param(
        3600.0,
        name="jobs.purge_interval_s",
        restart=True,
        gt=0,
        description="多久（秒）清一次保留期之外的审计记录",
    )


@lru_cache
def get_settings() -> KmsSettings:
    return KmsSettings()
