from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from rapidfuzz import fuzz

__all__ = ["EvidenceMatch", "MatchMode", "match_evidence", "normalize"]

MatchMode = Literal["quote", "passage"]

FUZZY_THRESHOLD = 90
_MIN_FUZZY_LEN = 8

_DROP = re.compile(r"[\s　]+")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    out = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat[0] in ("P", "S", "Z", "C"):
            continue
        out.append(ch)
    return _DROP.sub("", "".join(out))


@dataclass(frozen=True)
class EvidenceMatch:
    evidence_index: int
    rank: int | None
    kind: str


def match_evidence(
    quotes: list[str], chunks: list[str], *, mode: MatchMode = "quote"
) -> list[EvidenceMatch]:
    norm_chunks = [normalize(c) for c in chunks]
    out: list[EvidenceMatch] = []
    for i, quote in enumerate(quotes):
        q = normalize(quote)
        if not q:
            out.append(EvidenceMatch(i, None, "miss"))
            continue
        if mode == "passage":
            rank = next((r for r, c in enumerate(norm_chunks, 1) if c == q), None)
            out.append(EvidenceMatch(i, rank, "full" if rank else "miss"))
            continue
        found: EvidenceMatch | None = None
        for rank, c in enumerate(norm_chunks, 1):
            if q in c:
                found = EvidenceMatch(i, rank, "full")
                break
        if found is None:
            for rank, c in enumerate(norm_chunks, 1):
                joined = c + (norm_chunks[rank] if rank < len(norm_chunks) else "")
                if q in joined or (
                    len(q) >= _MIN_FUZZY_LEN and fuzz.partial_ratio(q, c) >= FUZZY_THRESHOLD
                ):
                    found = EvidenceMatch(i, rank, "partial")
                    break
        out.append(found or EvidenceMatch(i, None, "miss"))
    return out
