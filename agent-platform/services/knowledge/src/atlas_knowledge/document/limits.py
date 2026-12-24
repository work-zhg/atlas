"""入库的上限（系统参数，应用配置库）：运营应用「系统参数」里改，每次用到时读库，不用改环境变量再部署
（Demo 式代码排查 2026-12-17 #10）。登记在 ops/capacity.py 的 CONFIG_KEYS。

    ingest.upload_max_mb               单个文件多大（MB）
    ingest.max_documents_per_dataset   单个知识库最多几份文档（入库第 ③ 步配额检查）
    ingest.max_segment_length          自定义分段长度的上限（字符，同 Dify 的
                                       INDEXING_MAX_SEGMENTATION_TOKENS_LENGTH）
    ingest.llm_concurrency             入库时 LLM 增强（上下文补全、表格摘要）同时调几次
    ingest.contextual_doc_chars        上下文补全时整篇作为前缀送给模型的正文上限（字符）
"""

from __future__ import annotations

from dataclasses import dataclass

from atlas_appconfig import AppConfig, ConfigKey

__all__ = [
    "CONTEXTUAL_DOC_CHARS",
    "LLM_CONCURRENCY",
    "MAX_DOCUMENTS",
    "MAX_SEGMENT_LENGTH",
    "UPLOAD_MAX_MB",
    "UploadLimits",
]

MB = 1024 * 1024

UPLOAD_MAX_MB = ConfigKey(
    "ingest.upload_max_mb", int, default=50, description="上传的单个文件最大多少 MB"
)
MAX_DOCUMENTS = ConfigKey(
    "ingest.max_documents_per_dataset",
    int,
    default=5000,
    description="单个知识库最多多少份文档",
)
MAX_SEGMENT_LENGTH = ConfigKey(
    "ingest.max_segment_length",
    int,
    default=4000,
    description="自定义分段长度的上限（字符）",
)
LLM_CONCURRENCY = ConfigKey(
    "ingest.llm_concurrency",
    int,
    default=4,
    description="入库时 LLM 增强（上下文补全、表格摘要）同时调用几次",
)
CONTEXTUAL_DOC_CHARS = ConfigKey(
    "ingest.contextual_doc_chars",
    int,
    default=30_000,
    description=(
        "上下文补全时整篇文档作为前缀送给模型的正文上限（字符）；超出的长文档改用分段所在的邻近内容"
    ),
)


@dataclass(frozen=True)
class UploadLimits:
    """上传、分段预览这一次用的上限（一条查询读齐）。"""

    upload_max_bytes: int
    max_documents: int
    max_segment_length: int

    @classmethod
    async def load(cls, config: AppConfig) -> UploadLimits:
        mb, docs, seg = await config.get_many(UPLOAD_MAX_MB, MAX_DOCUMENTS, MAX_SEGMENT_LENGTH)
        return cls(max(1, mb) * MB, max(1, docs), max(1, seg))
