"""KMS 库的全部表：各领域在自己的包里定义，这里汇总给 alembic 和测试用。

    kms_key、kms_key_version   密钥与版本（keys/model.py）
    kms_key_material           包过的版本材料（material/vault.py）
    kms_grant                  密钥上的调用方（access/grants.py）
    kms_audit_event            审计（audit/log.py）

没有业务数据，也没有明文。
"""

from __future__ import annotations

from ..access.models import Grant
from ..audit.models import AuditEvent
from ..keys.model import Key, KeyVersion
from ..material.models import KeyMaterial
from .base import Base

__all__ = ["AuditEvent", "Base", "Grant", "Key", "KeyMaterial", "KeyVersion"]
