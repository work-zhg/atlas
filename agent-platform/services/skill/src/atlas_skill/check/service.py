"""PackageCheck：包检查对外的入口（c4-model/skill/code-check.html）。

    读包     load_zip · load_dir     读的时候做第 1 层（归档安全），不过就 ScanBlocked
    结构     parse                   第 2 层，不过就 ScanBlocked
    内容     content_scan            第 3 层，只记警告
    描述     similarity_scan         和已发布技能太像，只记警告

★ 全是纯函数：不碰数据库和对象存储。写不写、要不要人审，由技能版本决定。
"""

from __future__ import annotations

from pathlib import Path

from .package import ArchiveGuard, Limits, RawPackage
from .scanner import (
    ContentPatterns,
    DescriptionSimilarity,
    LayerResult,
    ParsedSkill,
    StructureCheck,
)

__all__ = ["PackageCheck"]


class PackageCheck:
    @staticmethod
    def load_zip(data: bytes, limits: Limits) -> RawPackage:
        return ArchiveGuard.read_zip(data, limits)

    @staticmethod
    def load_dir(path: Path, limits: Limits) -> RawPackage:
        return ArchiveGuard.read_dir(path, limits)

    @staticmethod
    def parse(pkg: RawPackage, *, description_max: int) -> ParsedSkill:
        return StructureCheck.parse(pkg, description_max=description_max)

    @staticmethod
    def content_scan(pkg: RawPackage) -> LayerResult:
        return ContentPatterns.scan(pkg)

    @staticmethod
    def similarity_scan(
        description: str, others: dict[str, str], *, threshold: float
    ) -> LayerResult:
        return DescriptionSimilarity.scan(description, others, threshold=threshold)
