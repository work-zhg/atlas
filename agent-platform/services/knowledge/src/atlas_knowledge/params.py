"""系统参数（应用配置库 atlas_appconfig）：本服务登记的全部 key 汇总在这里。运营应用「系统参数」改
（运营接口 /ops/v1/configs）。

    settings.py 里 param() 声明的          各服务的地址、用哪个模型、超时……
    document/limits.py、retrieval/…、models/…   定义在用它的地方，这里只登记
    capacity.default_storage_mb            默认的存储份额（ops/capacity.py 用）
"""

from __future__ import annotations

from atlas_appconfig import ConfigKey, param_keys

from .dataset.retrieval_config import HYBRID_THRESHOLDS, SEMANTIC_THRESHOLDS
from .document.limits import (
    CONTEXTUAL_DOC_CHARS,
    LLM_CONCURRENCY,
    MAX_DOCUMENTS,
    MAX_SEGMENT_LENGTH,
    UPLOAD_MAX_MB,
)
from .models.embedding import DEFAULT_EMBEDDING_MODEL
from .retrieval.retention import RETRIEVAL_LOG_DAYS
from .settings import KnowledgeSettings

__all__ = ["CONFIG_KEYS", "DEFAULT_STORAGE_MB"]

DEFAULT_STORAGE_MB = ConfigKey(
    "capacity.default_storage_mb",
    int,
    default=0,
    description="没单独定份额的租户：知识库文件的存储（MB，0 = 不限）",
)
#: 本服务在应用配置库里登记的全部 key（系统参数，只有运营中心能改）
CONFIG_KEYS = [
    DEFAULT_STORAGE_MB,
    RETRIEVAL_LOG_DAYS,
    DEFAULT_EMBEDDING_MODEL,
    SEMANTIC_THRESHOLDS,
    HYBRID_THRESHOLDS,
    UPLOAD_MAX_MB,
    MAX_DOCUMENTS,
    MAX_SEGMENT_LENGTH,
    LLM_CONCURRENCY,
    CONTEXTUAL_DOC_CHARS,
    *param_keys(KnowledgeSettings),
]
