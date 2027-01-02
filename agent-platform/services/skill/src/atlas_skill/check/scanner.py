from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

import yaml

from ..i18n import t
from ..schemas import SKILL_SLUG_PATTERN
from .items import kind_of
from .package import RawPackage, ScanBlocked

__all__ = [
    "ParsedSkill",
    "StructureCheck",
    "body_of",
    "only_description_changed",
    "with_description",
]

_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*(\n|\Z)", re.S)


@dataclass(frozen=True)
class ParsedSkill:
    slug: str
    description: str
    frontmatter: dict[str, Any]
    files: list[dict[str, Any]]
    content_hash: str
    size_bytes: int
    has_scripts: bool


def with_description(manual: str, description: str) -> str:
    match = _FRONTMATTER.match(manual)
    node = yaml.compose(match.group(1)) if match else None
    if match is None or not isinstance(node, yaml.MappingNode):
        raise ScanBlocked("structure", [t("structure.noFrontmatter")])
    quoted = json.dumps(description, ensure_ascii=False)
    front = match.group(1)
    for key, value in node.value:
        if key.value == "description":
            start, end = value.start_mark.index, value.end_mark.index
            tail = "\n" if front[start:end].endswith("\n") else ""
            front = f"{front[:start]}{quoted}{tail}{front[end:]}"
            break
    else:
        front = f"{front}\ndescription: {quoted}"
    return f"{manual[: match.start(1)]}{front}{manual[match.end(1) :]}"


def body_of(manual: str) -> str:
    match = _FRONTMATTER.match(manual)
    return (manual[match.end() :] if match else manual).strip()


def only_description_changed(before: str, after: str) -> bool:
    return with_description(before, "-") == with_description(after, "-")


class StructureCheck:
    @staticmethod
    def listed(
        files: Mapping[str, bytes], executable: Collection[str] = ()
    ) -> list[dict[str, Any]]:
        return [
            {
                "path": path,
                "size": len(body),
                "sha256": hashlib.sha256(body).hexdigest(),
                "executable": path in executable,
                "kind": kind_of(path, body, executable=path in executable),
            }
            for path, body in sorted(files.items())
        ]

    @staticmethod
    def content_hash_of(files: list[dict[str, Any]]) -> str:
        lines = "".join(
            f"{f['path']}\0{f['sha256']}\n" for f in sorted(files, key=lambda f: f["path"])
        )
        return "sha256:" + hashlib.sha256(lines.encode()).hexdigest()

    @staticmethod
    def parse(pkg: RawPackage, *, description_max: int) -> ParsedSkill:
        hits: list[str] = []
        raw = pkg.files.get("SKILL.md")
        frontmatter: dict[str, Any] = {}
        if raw is None:
            raise ScanBlocked("structure", [t("structure.noSkillFile")])
        text = raw.decode("utf-8", errors="replace")
        match = _FRONTMATTER.match(text)
        if not match:
            hits.append(t("structure.noFrontmatter"))
        else:
            try:
                loaded = yaml.safe_load(match.group(1))
            except yaml.YAMLError as exc:
                hits.append(t("structure.badYaml", exc=exc))
                loaded = None
            if loaded is not None and not isinstance(loaded, dict):
                hits.append(t("structure.notMapping"))
            elif isinstance(loaded, dict):
                frontmatter = loaded

        name = str(frontmatter.get("name") or "").strip()
        description = str(frontmatter.get("description") or "").strip()
        if match and not name:
            hits.append(t("structure.noName"))
        elif name and not re.match(SKILL_SLUG_PATTERN, name):
            hits.append(t("structure.badName", name=repr(name)))
        if match and not description:
            hits.append(t("structure.noDescription"))
        elif len(description) > description_max:
            hits.append(
                t(
                    "structure.descriptionTooLong",
                    count=len(description),
                    description_max=description_max,
                )
            )
        if hits:
            raise ScanBlocked("structure", hits)

        files = StructureCheck.listed(pkg.files, pkg.executable)
        return ParsedSkill(
            slug=name,
            description=description,
            frontmatter={
                str(k): v if isinstance(v, (str, int, float, bool, list, dict)) else str(v)
                for k, v in frontmatter.items()
            },
            files=files,
            content_hash=StructureCheck.content_hash_of(files),
            size_bytes=pkg.size,
            has_scripts=any(f["kind"] == "script" for f in files),
        )
