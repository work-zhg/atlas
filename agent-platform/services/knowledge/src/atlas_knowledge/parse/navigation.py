from __future__ import annotations

import re

__all__ = ["navigation_warning"]

_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)[^)]*\)")
_FENCED = re.compile(r"^(```|~~~).*?^\1", re.S | re.M)
_EXTERNAL = re.compile(r"^([a-z][a-z0-9+.-]*:|#|//)", re.I)
_IMAGE = re.compile(r"\.(png|jpe?g|gif|svg|webp|bmp)(\?.*)?$", re.I)

MIN_LINKS = 5
MIN_LINK_LINES = 0.25


def _internal(url: str) -> bool:
    return not _EXTERNAL.match(url) and not _IMAGE.search(url)


def navigation_warning(text: str) -> str | None:
    body = _FENCED.sub("", text)
    lines = [ln for ln in body.split("\n") if ln.strip() and not ln.lstrip().startswith("#")]
    if not lines:
        return None
    links = [u for u in _LINK.findall(body) if _internal(u)]
    if len(links) < MIN_LINKS:
        return None
    with_links = sum(1 for ln in lines if any(_internal(u) for u in _LINK.findall(ln)))
    if with_links / len(lines) < MIN_LINK_LINES:
        return None
    return (
        f"疑似导航页 / 目录页：{len(links)} 个指向其他文档的链接，本身没有多少正文。"
        "这类页面常在检索里排第一却答不了问题，没有实际内容的话建议停用"
    )
