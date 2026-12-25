from __future__ import annotations

from typing import Any

from ranx import Qrels, Run, evaluate

from ..schema import Question
from .matching import MatchMode, match_evidence

__all__ = ["score_retrieval"]


def _metric_names(k: int) -> dict[str, str]:
    return {"hit": f"hit_rate@{k}", "recall": f"recall@{k}", "mrr": f"mrr@{k}", "ndcg": f"ndcg@{k}"}


def score_retrieval(
    questions: dict[str, Question],
    rows: dict[str, dict[str, Any]],
    *,
    top_k: int,
    match: MatchMode = "quote",
) -> dict[str, dict[str, Any]]:
    per_q: dict[str, dict[str, Any]] = {}
    qrels: dict[str, dict[str, int]] = {}
    run: dict[str, dict[str, float]] = {}

    for qid, row in rows.items():
        q = questions[qid]
        chunks = (row.get("retrieval") or {}).get("chunks") or []
        texts = [c["text"] for c in chunks[:top_k]]
        item: dict[str, Any] = {"context_chars": sum(len(t) for t in texts)}
        quotes = [e.quote for e in q.evidence if e.quote]
        if not quotes:
            per_q[qid] = item
            continue
        matches = match_evidence(quotes, texts, mode=match)
        qrels[qid] = {f"e{m.evidence_index}": 1 for m in matches}
        ranked: dict[str, float] = {}
        hit_at: dict[int, list[int]] = {}
        for m in matches:
            if m.rank is not None:
                hit_at.setdefault(m.rank, []).append(m.evidence_index)
        for r in range(1, len(texts) + 1):
            ids = hit_at.get(r) or []
            if ids:
                for j, ev in enumerate(ids):
                    ranked[f"e{ev}"] = float(len(texts) - r + 1) - j * 1e-3
            else:
                ranked[f"m{r}"] = float(len(texts) - r + 1)
        run[qid] = ranked
        ranks = [m.rank for m in matches if m.rank is not None]
        item.update(
            first_rank=min(ranks) if ranks else None,
            partial=sum(1 for m in matches if m.kind == "partial"),
            matches=[
                {"evidence": m.evidence_index, "rank": m.rank, "kind": m.kind} for m in matches
            ],
        )
        per_q[qid] = item

    if qrels:
        names = _metric_names(top_k)
        for qid in qrels:
            run.setdefault(qid, {"m0": 0.0})
        scores = evaluate(
            Qrels(qrels), Run(run), list(names.values()), return_mean=False, make_comparable=True
        )
        order = list(Run(run).keys())
        for key, metric in names.items():
            values = scores[metric] if len(names) > 1 else scores
            for qid, v in zip(order, values, strict=True):
                per_q[qid][key] = float(v)
    return per_q
