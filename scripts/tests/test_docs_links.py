"""CLAUDE.md、开发指南、各服务的 README 里链接的文件都要在。文件改名、搬走时在这里就会发现。"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GUIDES = sorted((ROOT / "docs/guides").glob("*.md"))
READMES = sorted(ROOT.glob("*/services/*/README.md"))
DOCS = [ROOT / "CLAUDE.md", ROOT / "README.md", *GUIDES, *READMES]

_LINK = re.compile(r"\]\(([^)\s]+)\)")


def _broken(doc: Path) -> list[str]:
    links = [m.split("#")[0] for m in _LINK.findall(doc.read_text(encoding="utf-8"))]
    inside = [link for link in links if link and "://" not in link]
    return [link for link in inside if not (doc.parent / link).exists()]


@pytest.mark.parametrize("doc", DOCS, ids=lambda d: str(d.relative_to(ROOT)))
def test_links_point_to_existing_files(doc: Path) -> None:
    assert _broken(doc) == []


def test_every_guide_is_in_the_index() -> None:
    index = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert [d.name for d in GUIDES if f"(docs/guides/{d.name})" not in index] == []
