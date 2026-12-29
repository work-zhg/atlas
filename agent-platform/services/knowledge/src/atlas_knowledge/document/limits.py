from __future__ import annotations

from dataclasses import dataclass

from atlas_appconfig import AppConfig, ConfigKey

from ..i18n import t

__all__ = [
    "CONTEXTUAL_DOC_CHARS",
    "LLM_CONCURRENCY",
    "MAX_DOCUMENTS",
    "MAX_SEGMENT_LENGTH",
    "UPLOAD_MAX_MB",
    "UploadLimits",
]

MB = 1024 * 1024

UPLOAD_MAX_MB = ConfigKey("ingest.upload_max_mb", int, default=50, description=t("param.uploadMax"))
MAX_DOCUMENTS = ConfigKey(
    "ingest.max_documents_per_dataset",
    int,
    default=5000,
    description=t("param.documentMax"),
)
MAX_SEGMENT_LENGTH = ConfigKey(
    "ingest.max_segment_length",
    int,
    default=4000,
    description=t("param.segmentMax"),
)
LLM_CONCURRENCY = ConfigKey(
    "ingest.llm_concurrency",
    int,
    default=4,
    description=t("param.enhanceConcurrency"),
)
CONTEXTUAL_DOC_CHARS = ConfigKey(
    "ingest.contextual_doc_chars",
    int,
    default=30_000,
    description=(t("param.contextChars")),
)


@dataclass(frozen=True)
class UploadLimits:
    upload_max_bytes: int
    max_documents: int
    max_segment_length: int

    @classmethod
    async def load(cls, config: AppConfig) -> UploadLimits:
        mb, docs, seg = await config.get_many(UPLOAD_MAX_MB, MAX_DOCUMENTS, MAX_SEGMENT_LENGTH)
        return cls(max(1, mb) * MB, max(1, docs), max(1, seg))
