from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

__all__ = ["KeySpace"]

_SEGMENT_RE = re.compile(r"^[a-zA-Z0-9._:-]+$")
_TAG_BAD_RE = re.compile(r"[\s{}\x00-\x1f]")


def _clean_part(value: str | int | UUID, *, label: str) -> str:
    text = str(value)
    if not text or any(ord(ch) < 0x21 for ch in text):
        raise ValueError(f"Redis 键段 {label} 不能为空或包含空白/控制字符：{text!r}")
    return text


@dataclass(frozen=True)
class KeySpace:
    service: str
    domain: str
    prefix: str = "atlas"

    def __post_init__(self) -> None:
        for field_name, val in (
            ("prefix", self.prefix),
            ("service", self.service),
            ("domain", self.domain),
        ):
            if not val or not _SEGMENT_RE.match(val):
                raise ValueError(f"KeySpace.{field_name} 格式非法：{val!r}")

    def key(
        self,
        *parts: str | int | UUID,
        tenant: UUID | str | None = None,
        hash_tag: str | UUID | None = None,
    ) -> str:
        scope = f"t:{_clean_part(tenant, label='tenant')}" if tenant is not None else "sys"
        segments = [self.prefix, self.service, scope, self.domain]
        if hash_tag is not None:
            tag = str(hash_tag)
            if not tag or _TAG_BAD_RE.search(tag):
                raise ValueError(f"hash_tag 不能为空或包含大括号/空白/控制字符：{tag!r}")
            segments.append(f"{{{tag}}}")
        for idx, part in enumerate(parts):
            segments.append(_clean_part(part, label=f"parts[{idx}]"))
        return ":".join(segments)

    def pattern(self, *labels: str, has_tenant: bool = False) -> str:
        scope = "t:*" if has_tenant else "sys"
        suffix = ":".join(labels) if labels else "*"
        return f"{self.prefix}:{self.service}:{scope}:{self.domain}:{suffix}"

    def channel(self, *parts: str | int | UUID, tenant: UUID | str | None = None) -> str:
        return self.key(*parts, tenant=tenant)
