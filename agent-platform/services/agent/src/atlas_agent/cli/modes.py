from __future__ import annotations

from typing import Any

from atlas_engine.contracts.spec import ACP_MODE_ID, PLATFORM_MODE, CliSpec, acp_permission_mode

__all__ = ["ModeMapping"]


class ModeMapping:
    @staticmethod
    def platform_mode(cli: CliSpec, approval_mode: str | None) -> str:
        return acp_permission_mode(cli.permission_mode, approval_mode)

    @classmethod
    def to_cli(cls, cli: CliSpec, approval_mode: str | None) -> str:
        return ACP_MODE_ID[cls.platform_mode(cli, approval_mode)]

    @staticmethod
    def from_cli(mode: dict[str, Any]) -> dict[str, Any]:
        def platform(mode_id: Any) -> str | None:
            return PLATFORM_MODE.get(mode_id, mode_id) if isinstance(mode_id, str) else None

        return {
            "requested": platform(mode.get("requested")),
            "effective": platform(mode.get("effective")),
            "degraded": bool(mode.get("degraded")),
        }
