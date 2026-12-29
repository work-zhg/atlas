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
from .i18n import t
from .models.embedding import DEFAULT_EMBEDDING_MODEL
from .retrieval.retention import RETRIEVAL_LOG_DAYS
from .settings import KnowledgeSettings

__all__ = ["CONFIG_KEYS", "DEFAULT_STORAGE_MB"]

DEFAULT_STORAGE_MB = ConfigKey(
    "capacity.default_storage_mb",
    int,
    default=0,
    description=t("param.quota"),
)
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
