from __future__ import annotations

import copy
import uuid
from typing import Any

from ..db.models import DocForm, ProcessRules, RuleMode, SegmentationRule, StructureRule
from ..errors import Invalid
from ..i18n import t
from ..parse.docir import Block, DocIR
from ..ragdoc import Document, path_text, text_hash
from .cleaner import clean
from .splitter import RecursiveSplitter
from .structure import Embed, Parent, StructureChunker, StructureOptions

__all__ = [
    "AUTOMATIC_RULES",
    "HIERARCHICAL_DEFAULT_RULES",
    "STRUCTURE_TEXT_DEFAULTS",
    "Chunker",
]

HIERARCHICAL_DEFAULT_RULES: ProcessRules = {
    "pre_processing_rules": [
        {"id": "remove_extra_spaces", "enabled": True},
        {"id": "remove_urls_emails", "enabled": False},
    ],
    "segmentation": {"separator": "\n\n", "max_tokens": 1024, "chunk_overlap": 0},
    "parent_mode": "structure",
    "structure": {"max_heading_level": 3, "max_length": 3000, "min_length": 0},
    "subchunk_segmentation": {"separator": "\n", "max_tokens": 300, "chunk_overlap": 0},
}

STRUCTURE_TEXT_DEFAULTS: StructureRule = {
    "max_heading_level": 3,
    "max_length": 800,
    "min_length": 200,
}

AUTOMATIC_RULES: ProcessRules = {
    "pre_processing_rules": [
        {"id": "remove_extra_spaces", "enabled": True},
        {"id": "remove_urls_emails", "enabled": False},
    ],
    "structure": {**STRUCTURE_TEXT_DEFAULTS, "semantic_split": False},
}

_MIN_LENGTH = 50


def _about(label: str, problem: str) -> str:
    return t("segment.about", part=label, problem=problem) if label else problem


def _segmentation(raw: Any, *, max_length: int, label: str) -> SegmentationRule:
    if not isinstance(raw, dict):
        raise Invalid(_about(label, t("segment.noSettings")))
    sep = raw.get("separator", raw.get("delimiter", "\n"))
    if not isinstance(sep, str):
        raise Invalid(_about(label, t("segment.badSeparator")))
    try:
        size = int(raw.get("max_tokens", 500))
        overlap = int(raw.get("chunk_overlap", 0) or 0)
    except (TypeError, ValueError) as exc:
        raise Invalid(_about(label, t("segment.lengthNumber"))) from exc
    if size < _MIN_LENGTH or size > max_length:
        raise Invalid(_about(label, t("segment.lengthRange", least=_MIN_LENGTH, most=max_length)))
    if overlap < 0 or overlap >= size:
        raise Invalid(_about(label, t("segment.overlap")))
    return {"separator": sep, "max_tokens": size, "chunk_overlap": overlap}


def _structure(raw: Any, *, defaults: StructureRule, max_length: int) -> StructureRule:
    cfg: dict[str, Any] = {**defaults, **(raw if isinstance(raw, dict) else {})}
    try:
        level = int(cfg["max_heading_level"])
        size = int(cfg["max_length"])
        small = int(cfg["min_length"])
    except (TypeError, ValueError) as exc:
        raise Invalid(t("segment.headingNumbers")) from exc
    if not 1 <= level <= 6:
        raise Invalid(t("segment.headingLevel"))
    if size < 100 or size > max_length:
        raise Invalid(t("segment.headingMax", most=max_length))
    if small < 0 or small >= size:
        raise Invalid(t("segment.mergeBelow"))
    return {
        "max_heading_level": level,
        "max_length": size,
        "min_length": small,
        "semantic_split": bool(cfg.get("semantic_split", False)),
    }


class Chunker:
    @staticmethod
    def normalize_rule(
        mode: str, rules: dict[str, Any] | None, *, doc_form: DocForm, max_length: int
    ) -> tuple[RuleMode, ProcessRules]:
        from ..parse import PARSER_OPTIONS

        parser = (rules or {}).get("parser") or "auto"
        if parser not in PARSER_OPTIONS:
            raise Invalid(t("segment.badParser", options=list(PARSER_OPTIONS)))
        kind, out = _normalize_rule(mode, rules, doc_form=doc_form, max_length=max_length)
        if parser != "auto":
            out["parser"] = parser
        return kind, out

    @staticmethod
    def transform_text(
        documents: list[Document],
        *,
        doc_form: DocForm,
        rules: ProcessRules,
        preview_limit: int | None = None,
    ) -> list[Document]:
        if doc_form == "text_model" and "structure" in rules:
            return _structure_nodes(
                documents, rules, child_max_length=0, preview_limit=preview_limit
            )

        if doc_form == "text_model":
            splitter = _splitter(rules["segmentation"])
            out: list[Document] = []
            for doc in documents:
                out.extend(_nodes(clean(doc.page_content, rules), splitter, doc.metadata))
                if preview_limit and len(out) >= preview_limit:
                    return out[:preview_limit]
            return out

        if doc_form == "hierarchical_model" and rules["parent_mode"] == "structure":
            return _structure_nodes(
                documents,
                rules,
                child_max_length=rules["subchunk_segmentation"]["max_tokens"],
                preview_limit=preview_limit,
            )

        if doc_form == "hierarchical_model":
            child_splitter = _splitter(rules["subchunk_segmentation"])
            if rules["parent_mode"] == "full_doc":
                content = clean("\n".join(d.page_content for d in documents), rules).strip()
                if not content:
                    return []
                meta = dict(documents[0].metadata) if documents else {}
                meta.pop("page", None)
                parent = Document(
                    page_content=content,
                    metadata={**meta, "doc_id": str(uuid.uuid4()), "doc_hash": text_hash(content)},
                )
                parent.children = _nodes(content, child_splitter, {})
                if preview_limit:
                    parent.children = parent.children[:preview_limit]
                return [parent]

            parent_splitter = _splitter(rules["segmentation"])
            parents: list[Document] = []
            for doc in documents:
                for parent in _nodes(clean(doc.page_content, rules), parent_splitter, doc.metadata):
                    parent.children = _nodes(parent.page_content, child_splitter, {})
                    parents.append(parent)
                    if preview_limit and len(parents) >= preview_limit:
                        return parents
            return parents

        raise Invalid(t("segment.badForm", form=doc_form))

    @staticmethod
    def transform(
        ir: DocIR,
        *,
        doc_form: DocForm,
        rules: ProcessRules,
        preview_limit: int | None = None,
        embed: Embed | None = None,
        doc_title: str | None = None,
    ) -> list[Document]:
        source = str(ir.meta.get("source") or "")
        title = doc_title if doc_title is not None else doc_title_of(ir)
        child_len = _structured(doc_form, rules)
        if child_len is not None:
            opts = _structure_opts(rules, child_len, embed)
            if ir.is_plain_text:
                text = clean(ir.plain_text(), rules)
                sections = StructureChunker.sections(text, opts.max_heading_level)
            else:
                sections = StructureChunker.sections_of_blocks(
                    _clean_blocks(ir, rules), opts.max_heading_level
                )
            return _parent_nodes(
                StructureChunker.parents(sections, opts),
                opts,
                {"source": source},
                preview_limit=preview_limit,
                doc_title=title,
            )
        documents = (
            [Document(page_content=ir.plain_text(), metadata={"source": source})]
            if ir.is_plain_text
            else ir.page_documents(source)
        )
        nodes = Chunker.transform_text(
            [d for d in documents if d.page_content.strip()],
            doc_form=doc_form,
            rules=rules,
            preview_limit=preview_limit,
        )
        for n in nodes:
            n.metadata["context"] = title
            for c in n.children or []:
                c.metadata["context"] = _join_ctx(title, c.metadata.get("context"))
            if (page := n.metadata.get("page")) is not None:
                n.metadata.setdefault("source_locator", {"pages": [page]})
        return nodes


def _normalize_rule(
    mode: str, rules: dict[str, Any] | None, *, doc_form: DocForm, max_length: int
) -> tuple[RuleMode, ProcessRules]:
    if doc_form == "hierarchical_model":
        if mode != "hierarchical":
            raise Invalid(t("segment.parentRule"))
        merged: dict[str, Any] = {**copy.deepcopy(HIERARCHICAL_DEFAULT_RULES), **(rules or {})}
        parent_mode = merged.get("parent_mode")
        if parent_mode not in ("structure", "paragraph", "full_doc"):
            raise Invalid(t("segment.parentMode"))
        out: ProcessRules = {
            "pre_processing_rules": list(merged.get("pre_processing_rules") or []),
            "parent_mode": parent_mode,
            "subchunk_segmentation": _segmentation(
                merged.get("subchunk_segmentation"), max_length=max_length, label=t("segment.chunk")
            ),
        }
        if parent_mode == "paragraph":
            out["segmentation"] = _segmentation(
                merged.get("segmentation"), max_length=max_length, label=t("segment.parent")
            )
        elif parent_mode == "structure":
            out["structure"] = _structure(
                merged.get("structure"),
                defaults=HIERARCHICAL_DEFAULT_RULES["structure"],
                max_length=max_length,
            )
        return "hierarchical", out
    if doc_form == "text_model":
        if mode == "automatic":
            return "automatic", copy.deepcopy(AUTOMATIC_RULES)
        rules = rules or {}
        if mode == "structure":
            return "structure", {
                "pre_processing_rules": list(rules.get("pre_processing_rules") or []),
                "structure": _structure(
                    rules.get("structure"), defaults=STRUCTURE_TEXT_DEFAULTS, max_length=max_length
                ),
            }
        if mode != "custom":
            raise Invalid(t("segment.generalRule"))
        return "custom", {
            "pre_processing_rules": list(rules.get("pre_processing_rules") or []),
            "segmentation": _segmentation(
                rules.get("segmentation"), max_length=max_length, label=""
            ),
        }
    raise Invalid(t("segment.badForm", form=doc_form))


def _splitter(seg: SegmentationRule) -> RecursiveSplitter:
    return RecursiveSplitter(
        chunk_size=seg["max_tokens"],
        chunk_overlap=seg["chunk_overlap"],
        fixed_separator=seg["separator"],
    )


def _strip_leading_punct(text: str) -> str:
    text = text.strip()
    if text.startswith((".", "。")):
        text = text[1:].strip()
    return text


def _nodes(text: str, splitter: RecursiveSplitter, meta: dict[str, Any]) -> list[Document]:
    out: list[Document] = []
    for chunk in splitter.split_text(text):
        content = _strip_leading_punct(chunk)
        if not content:
            continue
        md = dict(meta)
        md["doc_id"] = str(uuid.uuid4())
        md["doc_hash"] = text_hash(content)
        out.append(Document(page_content=content, metadata=md))
    return out


def _structure_opts(
    rules: ProcessRules, child_max_length: int, embed: Embed | None = None
) -> StructureOptions:
    cfg = rules["structure"]
    return StructureOptions(
        max_heading_level=cfg["max_heading_level"],
        max_length=cfg["max_length"],
        min_length=cfg["min_length"],
        child_max_length=child_max_length,
        embed=embed if cfg.get("semantic_split") else None,
    )


def _join_ctx(*parts: str | None) -> str:
    return "\n".join(p for p in parts if p)


def _parent_nodes(
    parents: list[Parent],
    opts: StructureOptions,
    meta: dict[str, Any],
    *,
    preview_limit: int | None,
    doc_title: str = "",
) -> list[Document]:
    out: list[Document] = []
    for p in parents:
        md: dict[str, Any] = {
            **meta,
            "doc_id": str(uuid.uuid4()),
            "doc_hash": text_hash(p.content),
            "title_path": p.path,
            "context": _join_ctx(doc_title, path_text(p.path)),
        }
        if (loc := p.locator()) is not None:
            md["source_locator"] = loc
        node = Document(page_content=p.content, metadata=md)
        if opts.child_max_length:
            node.children = [
                Document(
                    page_content=text_,
                    metadata={
                        "doc_id": str(uuid.uuid4()),
                        "doc_hash": text_hash(text_),
                        "context": _join_ctx(doc_title, ctx),
                    },
                )
                for text_, ctx in StructureChunker.children(p, opts)
            ]
        out.append(node)
        if preview_limit and len(out) >= preview_limit:
            break
    return out


def _structure_nodes(
    documents: list[Document],
    rules: ProcessRules,
    *,
    child_max_length: int,
    preview_limit: int | None,
) -> list[Document]:
    text = clean("\n\n".join(d.page_content for d in documents), rules)
    opts = _structure_opts(rules, child_max_length)
    meta = dict(documents[0].metadata) if documents else {}
    meta.pop("page", None)
    parents = StructureChunker.parents(
        StructureChunker.sections(text, opts.max_heading_level), opts
    )
    return _parent_nodes(parents, opts, meta, preview_limit=preview_limit)


def _clean_blocks(ir: DocIR, rules: ProcessRules) -> list[Block]:
    out = []
    for b in ir.blocks:
        if b.type in ("table", "image") or not b.text:
            out.append(b)
            continue
        out.append(copy.replace(b, text=clean(b.text, rules)))
    return out


def _structured(doc_form: DocForm, rules: ProcessRules) -> int | None:
    if doc_form == "text_model" and "structure" in rules:
        return 0
    if doc_form == "hierarchical_model" and rules.get("parent_mode") == "structure":
        return int(rules["subchunk_segmentation"]["max_tokens"])
    return None


def doc_title_of(ir: DocIR, fallback: str = "") -> str:
    title = str(ir.meta.get("title") or "").strip()
    if title:
        return title
    name = str(ir.meta.get("source") or fallback)
    return name.rsplit("/", 1)[-1].rsplit(".", 1)[0]
