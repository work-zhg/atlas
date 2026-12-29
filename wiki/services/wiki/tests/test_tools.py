from __future__ import annotations

from pathlib import Path

import yaml
from atlas_mcpgateway.upstream import rest
from atlas_wiki.api.app import create_app

ROOT = Path(__file__).resolve().parents[4]


def test_the_registered_tools_match_the_api_and_the_skill() -> None:
    registered = yaml.safe_load((ROOT / "deploy/server/mcp-wiki.yaml").read_text())["tools"]
    skill = (ROOT / "wiki/skill/package/SKILL.md").read_text()
    api = create_app().openapi()["paths"]
    for tool in registered:
        rest.check_name(tool["name"])
        mapping = rest.validate(tool["mapping"])
        known = api[mapping["path"]][mapping["method"].lower()]["parameters"]
        asked = {(p["name"], p["in"]) for p in tool["mapping"]["params"]}
        assert asked <= {(p["name"], p["in"]) for p in known}, tool["name"]
        assert f"`{tool['name']}`" in skill
