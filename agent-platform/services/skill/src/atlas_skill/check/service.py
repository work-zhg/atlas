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
