from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Annotated, Any, Literal, TypedDict

from atlas_appconfig import AppConfig, ConfigKey
from pydantic import SkipValidation

from ..errors import Invalid

__all__ = [
    "DEFAULT_RETRIEVAL_CONFIG",
    "HYBRID_THRESHOLDS",
    "SEMANTIC_THRESHOLDS",
    "RetrievalConfig",
    "RetrievalSettings",
    "RetrievalSettingsOut",
    "suggested_thresholds",
]

type SearchMethod = Literal["semantic_search", "full_text_search", "hybrid_search"]
type RerankingMode = Literal["reranking_model", "weighted_score"]

SEARCH_METHODS: tuple[SearchMethod, ...] = ("semantic_search", "full_text_search", "hybrid_search")


class RerankingModel(TypedDict):
    provider: str
    model: str


class VectorSetting(TypedDict):
    vector_weight: float


class KeywordSetting(TypedDict):
    keyword_weight: float


class RerankWeights(TypedDict):
    vector_setting: VectorSetting
    keyword_setting: KeywordSetting


class RetrievalSettings(TypedDict):
    """一份补全了的检索设置。每一项是什么意思见 DEFAULT_RETRIEVAL_CONFIG。"""

    search_method: SearchMethod
    top_k: int
    score_threshold_enabled: bool
    score_threshold: float
    reranking_enable: bool
    reranking_mode: RerankingMode
    reranking_model: RerankingModel
    weights: RerankWeights
    multi_query: bool
    adaptive_multi_query_threshold: float
    hyde: bool
    decompose: bool
    filter_extraction: bool
    routing_threshold: int
    max_per_document: int
    mmr_enable: bool
    mmr_lambda: float
    merge_adjacent: bool


type RetrievalSettingsOut = Annotated[RetrievalSettings, SkipValidation]

DEFAULT_RETRIEVAL_CONFIG: RetrievalSettings = {
    "search_method": "semantic_search",
    "top_k": 4,
    "score_threshold_enabled": False,
    "score_threshold": 0.5,
    "reranking_enable": False,
    "reranking_mode": "weighted_score",
    "reranking_model": {"provider": "fastembed", "model": ""},
    "weights": {
        "vector_setting": {"vector_weight": 0.7},
        "keyword_setting": {"keyword_weight": 0.3},
    },
    "multi_query": False,
    "adaptive_multi_query_threshold": 0.0,
    "hyde": False,
    "decompose": False,
    "filter_extraction": True,
    "routing_threshold": 20,
    "max_per_document": 0,
    "mmr_enable": False,
    "mmr_lambda": 0.7,
    "merge_adjacent": False,
}

_BOOLS = ("multi_query", "hyde", "decompose", "filter_extraction", "mmr_enable", "merge_adjacent")


NEW_DATASET_SEARCH_METHOD = "hybrid_search"
SEMANTIC_THRESHOLDS = ConfigKey(
    "retrieval.threshold.semantic_search",
    dict[str, float],
    default={"BAAI/bge-small-zh-v1.5": 0.55, "qwen3-embedding-4b": 0.50},
    description="新建知识库按向量模型默认开的语义检索门槛（模型名 → 门槛，只填校准过的）",
)
HYBRID_THRESHOLDS = ConfigKey(
    "retrieval.threshold.hybrid_search",
    dict[str, float],
    default={"BAAI/bge-small-zh-v1.5": 0.42},
    description="新建知识库按向量模型默认开的混合检索门槛（模型名 → 门槛，只填校准过的）",
)
_THRESHOLD_KEYS = {"semantic_search": SEMANTIC_THRESHOLDS, "hybrid_search": HYBRID_THRESHOLDS}


async def suggested_thresholds(config: AppConfig, model: str) -> dict[str, float]:
    values = await config.get_many(*_THRESHOLD_KEYS.values())
    return {m: v[model] for m, v in zip(_THRESHOLD_KEYS, values, strict=True) if model in v}


class RetrievalConfig(dict[str, Any]):
    @classmethod
    def for_new_dataset(
        cls, raw: dict[str, Any] | None, *, suggested: Mapping[str, float]
    ) -> RetrievalConfig:
        raw = dict(raw or {})
        if not raw.get("search_method"):
            raw["search_method"] = NEW_DATASET_SEARCH_METHOD
        threshold = suggested.get(raw["search_method"])
        if threshold is not None and raw.get("score_threshold_enabled") is None:
            raw["score_threshold_enabled"] = True
            raw.setdefault("score_threshold", threshold)
        return cls.normalize(raw)

    @classmethod
    def normalize(cls, raw: Mapping[str, Any] | None) -> RetrievalConfig:
        cfg = cls(copy.deepcopy(DEFAULT_RETRIEVAL_CONFIG))
        for key, value in (raw or {}).items():
            if key in cfg and value is not None:
                cfg[key] = value
        if cfg["search_method"] not in SEARCH_METHODS:
            raise Invalid(f"不支持的检索方式：{cfg['search_method']}")
        try:
            cfg["top_k"] = int(cfg["top_k"])
            cfg["score_threshold"] = float(cfg["score_threshold"])
        except (TypeError, ValueError) as exc:
            raise Invalid("top_k / score_threshold 格式错误") from exc
        if not 1 <= cfg["top_k"] <= 20:
            raise Invalid("top_k 须在 1 ~ 20 之间")
        if not 0 <= cfg["score_threshold"] <= 1:
            raise Invalid("score_threshold 须在 0 ~ 1 之间")
        for key in _BOOLS:
            cfg[key] = bool(cfg[key])
        try:
            cfg["max_per_document"] = int(cfg["max_per_document"])
            cfg["mmr_lambda"] = float(cfg["mmr_lambda"])
            cfg["routing_threshold"] = int(cfg["routing_threshold"])
            cfg["adaptive_multi_query_threshold"] = float(cfg["adaptive_multi_query_threshold"])
        except (TypeError, ValueError) as exc:
            raise Invalid("max_per_document / mmr_lambda / routing_threshold 格式错误") from exc
        if not 0 <= cfg["adaptive_multi_query_threshold"] <= 1:
            raise Invalid("adaptive_multi_query_threshold 须在 0 ~ 1 之间")
        if cfg["max_per_document"] < 0 or not 0 <= cfg["mmr_lambda"] <= 1:
            raise Invalid("max_per_document 须 ≥ 0，mmr_lambda 须在 0 ~ 1 之间")
        if cfg["reranking_mode"] not in ("reranking_model", "weighted_score"):
            raise Invalid("reranking_mode 只能是 reranking_model 或 weighted_score")
        if cfg["search_method"] == "hybrid_search":
            cfg["reranking_enable"] = True
        if cfg["reranking_enable"] and cfg["reranking_mode"] == "weighted_score":
            try:
                vw = float(cfg["weights"]["vector_setting"]["vector_weight"])
                kw = float(cfg["weights"]["keyword_setting"]["keyword_weight"])
            except (KeyError, TypeError, ValueError) as exc:
                raise Invalid("加权重排需要 weights.vector_setting / keyword_setting") from exc
            if vw < 0 or kw < 0 or abs(vw + kw - 1.0) > 1e-6:
                raise Invalid("向量权重与关键词权重之和须为 1")
        return cfg
