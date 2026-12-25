from __future__ import annotations

from atlas_tenancy import TenantNaming

__all__ = [
    "DRAFTS_PREFIX",
    "MARKET_PREFIX",
    "PUBLISHED_PREFIX",
    "StorageLayout",
]

PUBLISHED_PREFIX = "_skills"
DRAFTS_PREFIX = "_skills_drafts"
MARKET_PREFIX = "_market/skills"


class StorageLayout:
    @staticmethod
    def published(slug: str, version: int) -> str:
        return TenantNaming.object_prefix(PUBLISHED_PREFIX, slug, str(version)) + "/"

    @staticmethod
    def draft(upload_id: str) -> str:
        return TenantNaming.object_prefix(DRAFTS_PREFIX, upload_id) + "/"

    @staticmethod
    def market(slug: str, version: int) -> str:
        return f"{MARKET_PREFIX}/{slug}/{version}/"

    @staticmethod
    def legacy(slug: str, version: int) -> str:
        return f"{PUBLISHED_PREFIX}/{slug}/{version}/"
