"""识别导航页 / 目录页：主要内容是指向站内其他文档的链接，本身没有答案。

这类页面在检索里抢第一名（分段与检索评估 2026-12-15：JavaGuide 的 48 篇 README 占了
17%–27% 的第一名，停用后本集·混合首条命中 56.8% → 78.4%）。识别出来只在解析报告里提示
「建议停用」，不自动处理：有的目录页本身也有用（比如学习路线），由维护人决定。

规则（JavaGuide 462 篇校准）：站内文档链接（相对路径、不是图片）≥ 5 个，且含站内链接的行
占正文行（不算标题、代码块）≥ 25%。48 篇 README 命中 46 篇；正文命中 4 篇，都是导航性质的
（首页、学习计划）。书单、开源项目推荐这类链外部网址、每条有介绍的不会命中。
"""

from __future__ import annotations

import re

__all__ = ["navigation_warning"]

_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)[^)]*\)")
_FENCED = re.compile(r"^(```|~~~).*?^\1", re.S | re.M)
#: 外部地址（http:、mailto: …）、页内锚点、协议相对地址
_EXTERNAL = re.compile(r"^([a-z][a-z0-9+.-]*:|#|//)", re.I)
_IMAGE = re.compile(r"\.(png|jpe?g|gif|svg|webp|bmp)(\?.*)?$", re.I)

MIN_LINKS = 5
MIN_LINK_LINES = 0.25


def _internal(url: str) -> bool:
    return not _EXTERNAL.match(url) and not _IMAGE.search(url)


def navigation_warning(text: str) -> str | None:
    """像导航页就返回一句提示，否则 None。"""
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
