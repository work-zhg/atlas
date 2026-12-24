"""库的默认检索设置（c4-model/knowledge/code-dataset.html · RetrievalConfig）。

设置存在库上，召回测试和智能体可以按次覆盖。怎么用这些设置检索在 retrieval/pipeline.py。
"""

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
#: 重排模型；或按权重合并两路分数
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


#: 接口里给出库上存着的设置。不校验：早先存的可能少几项（用的时候才补默认值）
type RetrievalSettingsOut = Annotated[RetrievalSettings, SkipValidation]

#: 同 Dify 的默认检索设置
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
    # ── 查询理解（§7.1）。对话改写在有历史且问题含指代 / 过短时自动做，不用开关
    "multi_query": False,
    #: 自适应多查询：首轮最高分低于它时自动生成多个表述再检索一次；0 = 关
    "adaptive_multi_query_threshold": 0.0,
    "hyde": False,
    "decompose": False,
    #: 库里定义了允许抽取的元数据字段时，从问题里抽过滤条件
    "filter_extraction": True,
    #: 一次查的库超过这个数才先让模型按介绍挑库。★ 挑一次库要 1–3 秒（模型不可用时更久），
    #: 而 20 个库并发召回也就一两百毫秒：库不多时全查更快、召回也更全（多知识集压测 2026-12-15）
    "routing_threshold": 20,
    # ── 结果多样性（§7.3）
    #: 同一文档最多返回几个分段；0 = 不限
    "max_per_document": 0,
    "mmr_enable": False,
    #: MMR 的 λ：越大越偏相关性，越小越偏多样性
    "mmr_lambda": 0.7,
    #: 同一文档里位置相邻、都命中的分段合并成一个结果
    "merge_adjacent": False,
}

_BOOLS = ("multi_query", "hyde", "decompose", "filter_extraction", "mmr_enable", "merge_adjacent")


#: 新建库的默认检索方式。★ 只用于新建库：请求里没给的项仍按 DEFAULT_RETRIEVAL_CONFIG（语义）补，
#: 否则只传 top_k 的多库请求（Atlas）会变成合并后再整体重排。混合检索在专有名词明确的问题上
#: 明显更好（分段与检索评估 2026-12-15：本集前 4 命中 90.6% → 95.7%，前 10 命中 → 99.3%）
NEW_DATASET_SEARCH_METHOD = "hybrid_search"
#: 向量模型（库里记的模型名）→ 建议门槛：新建库时默认开启，按检索方式各一个系统参数。
#: 只登记校准过的模型，没登记的不开；换模型、重新校准时运营在系统参数里改，不用发版。
#: 默认值是到 2026-12-16 为止校准过的（JavaGuide 的 139 个真人问题 + 30 个无关问题）：
#:   bge-small-zh-v1.5   语义 0.55、混合 0.42 都不损失召回，六成以上的无关问题查空
#:   qwen3-embedding-4b  语义 0.50 正例全保留、无关问题全挡住；混合没校准，不给
#: 关键词检索的分数是 BM25 原始分，没有通用尺度，不给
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
    """这个向量模型各检索方式登记过的建议门槛（没登记的检索方式不在里面）。"""
    values = await config.get_many(*_THRESHOLD_KEYS.values())
    return {m: v[model] for m, v in zip(_THRESHOLD_KEYS, values, strict=True) if model in v}


class RetrievalConfig(dict[str, Any]):
    """一份规范化过的检索设置。就是能直接存进库的 JSON（所以是 dict），项目见
    DEFAULT_RETRIEVAL_CONFIG。
    """

    @classmethod
    def for_new_dataset(
        cls, raw: dict[str, Any] | None, *, suggested: Mapping[str, float]
    ) -> RetrievalConfig:
        """新建库的检索设置：没给检索方式默认混合；没给门槛时按建议值开启（suggested_thresholds）。"""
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
        """补默认值、钳住取值范围；多余的项不要，不合法就报错。"""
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
        # ★ 混合检索必须重排：两路分数（余弦 / BM25）不可直接比较（同 Dify）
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
