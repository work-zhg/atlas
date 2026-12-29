from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, ClassVar

import yaml

from ..i18n import t
from ..schemas import SKILL_SLUG_PATTERN
from .package import RawPackage, ScanBlocked

__all__ = [
    "ContentPatterns",
    "DescriptionSimilarity",
    "LayerResult",
    "ParsedSkill",
    "StructureCheck",
]

_SCRIPT_EXT = (".py", ".sh", ".bash", ".zsh", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".ps1")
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


def _is_script(path: str, body: bytes, executable: bool) -> bool:
    return (
        path.startswith("scripts/")
        or path.lower().endswith(_SCRIPT_EXT)
        or body.startswith(b"#!")
        or executable
    )


class StructureCheck:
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

        files = [
            {
                "path": path,
                "size": len(body),
                "sha256": hashlib.sha256(body).hexdigest(),
                "executable": path in pkg.executable,
            }
            for path, body in sorted(pkg.files.items())
        ]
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
            has_scripts=any(_is_script(p, b, p in pkg.executable) for p, b in pkg.files.items()),
        )


_RULES: tuple[tuple[str, re.Pattern[str], bool], ...] = (
    (t("pattern.privateKey"), re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), False),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), False),
    (t("pattern.apiKey"), re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), False),
    (t("pattern.bearerToken"), re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{24,}"), False),
    (t("pattern.downloadAndRun"), re.compile(r"(?i)\b(curl|wget)\b[^\n|]*\|\s*(ba|z)?sh\b"), False),
    (t("pattern.deleteRoot"), re.compile(r"\brm\s+-[a-z]*r[a-z]*f?\s+/(\s|$|\*)"), False),
    (t("pattern.directIp"), re.compile(r"https?://\d{1,3}(\.\d{1,3}){3}"), False),
    (
        t("pattern.promptInjection"),
        re.compile(
            r"(?i)(ignore\s+(all\s+)?(previous|prior|above)\s+instructions"
            r"|disregard\s+(the\s+)?system\s+prompt|you\s+are\s+now\s+"
            r"|忽略(之前|以上|前面|上述)的?(所有)?(指令|指示|规则)|你现在是)"
        ),
        False,
    ),
    (
        t("pattern.externalCommand"),
        re.compile(r"\b(subprocess|os\.system|os\.popen|child_process)\b"),
        True,
    ),
    (t("pattern.dynamicCode"), re.compile(r"\b(eval|exec)\s*\("), True),
)


@dataclass(frozen=True)
class LayerResult:
    MAX_HITS: ClassVar[int] = 200

    hits: tuple[str, ...] = ()

    @classmethod
    def of(cls, hits: list[str]) -> LayerResult:
        return cls(tuple(hits[: cls.MAX_HITS]))

    @property
    def result(self) -> str:
        return "warn" if self.hits else "pass"

    def as_json(self) -> dict[str, Any]:
        return {"result": self.result, "hits": list(self.hits)}


class ContentPatterns:
    @staticmethod
    def scan(pkg: RawPackage) -> LayerResult:
        hits: list[str] = []
        for path, body in sorted(pkg.files.items()):
            if b"\x00" in body[:1024]:
                continue
            script = _is_script(path, body, path in pkg.executable)
            text = body.decode("utf-8", errors="ignore")
            for lineno, line in enumerate(text.splitlines(), 1):
                for name, pattern, scripts_only in _RULES:
                    if scripts_only and not script:
                        continue
                    if pattern.search(line):
                        hits.append(t("check.hit", path=path, line=lineno, name=name))
        return LayerResult.of(hits)


class DescriptionSimilarity:
    @staticmethod
    def _grams(text: str) -> set[str]:
        norm = re.sub(r"\s+", " ", text.lower()).strip()
        return {norm[i : i + 3] for i in range(max(len(norm) - 2, 1))}

    @classmethod
    def score(cls, a: str, b: str) -> float:
        ga, gb = cls._grams(a), cls._grams(b)
        return len(ga & gb) / len(ga | gb) if ga and gb else 0.0

    @classmethod
    def scan(cls, description: str, others: dict[str, str], *, threshold: float) -> LayerResult:
        return LayerResult.of(
            [
                t("check.similar", slug=slug, score=f"{score:.2f}")
                for slug, text in sorted(others.items())
                if (score := cls.score(description, text)) >= threshold
            ]
        )
