from __future__ import annotations

import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, TypedDict

from opentelemetry.trace import Span

from ..index.vdb import Hit
from ..ragdoc import Document
from ..telemetry import SPAN_KIND, set_content, tracer

__all__ = ["RetrievalRecorder", "Stage"]

_SPAN_TOP = 10


def _item(x: Hit | Document | Any) -> dict[str, Any]:
    if isinstance(x, Hit):
        return {
            "point": x.id,
            "segment": x.payload.get("segment_uuid"),
            "kind": x.payload.get("kind") or "segment",
            "score": round(float(x.score), 6),
        }
    if isinstance(x, Document):
        m = x.metadata
        return {
            "point": m.get("point_id"),
            "segment": m.get("segment_uuid"),
            "kind": m.get("kind") or "segment",
            "score": round(float(m.get("score") or 0.0), 6),
        }
    return {"point": None, "segment": x.segment_uuid, "kind": "segment", "score": round(x.score, 6)}


def _by_segment(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for rank, it in enumerate(items, 1):
        sid = it["segment"]
        if not sid:
            continue
        cur = out.get(sid)
        if cur is None:
            out[sid] = {"segment": sid, "rank": rank, "score": it["score"], "points": 1}
        else:
            cur["points"] += 1
    return list(out.values())


class StageOut(TypedDict):
    name: str
    dataset_uuid: str | None
    elapsed_ms: float
    attrs: dict[str, Any]
    count: int
    items: list[dict[str, Any]]


@dataclass
class Stage:
    name: str
    dataset_uuid: str | None = None
    items: list[dict[str, Any]] | None = None
    count: int = 0
    elapsed_ms: float = 0.0
    attrs: dict[str, Any] = field(default_factory=dict)
    span: Span | None = None

    def set(self, xs: Sequence[Any], **attrs: Any) -> None:
        points = [_item(x) for x in xs]
        self.count = len(points)
        self.items = _by_segment(points)
        self.attrs.update(attrs)
        if self.span is not None:
            self.span.set_attribute("knowledge.candidates", self.count)
            top = points[:_SPAN_TOP]
            self.span.set_attribute("knowledge.top_scores", [i["score"] for i in top])
            self.span.set_attribute("knowledge.top_segments", [str(i["segment"]) for i in top])
            for k, v in attrs.items():
                if isinstance(v, (str, int, float, bool)):
                    self.span.set_attribute(f"knowledge.{k}", v)
            contents = [getattr(x, "page_content", None) for x in xs[:_SPAN_TOP]]
            if any(contents):
                set_content(self.span, output=contents, level="full")

    def as_dict(self) -> StageOut:
        return {
            "name": self.name,
            "dataset_uuid": self.dataset_uuid,
            "elapsed_ms": round(self.elapsed_ms, 1),
            "attrs": self.attrs,
            "count": self.count,
            "items": self.items or [],
        }


class RetrievalRecorder:
    def __init__(self) -> None:
        self.stages: list[Stage] = []

    @contextmanager
    def stage(
        self,
        name: str,
        *,
        dataset_uuid: str | None = None,
        span_kind: str | None = None,
        **attrs: Any,
    ) -> Iterator[Stage]:
        st = Stage(name, dataset_uuid, attrs={k: v for k, v in attrs.items() if v is not None})
        self.stages.append(st)
        with tracer().start_as_current_span(f"knowledge.{name}") as span:
            st.span = span
            if span_kind:
                span.set_attribute(SPAN_KIND, span_kind)
            if dataset_uuid:
                span.set_attribute("knowledge.dataset_uuid", dataset_uuid)
            for k, v in st.attrs.items():
                if isinstance(v, (str, int, float, bool)):
                    span.set_attribute(f"knowledge.{k}", v)
            t = time.perf_counter()
            try:
                yield st
            finally:
                st.elapsed_ms = (time.perf_counter() - t) * 1000
                st.span = None
        if st.items is None:
            self.stages.remove(st)

    def dump(self) -> list[StageOut]:
        return [s.as_dict() for s in self.stages]
