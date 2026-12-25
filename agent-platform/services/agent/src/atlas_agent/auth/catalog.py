from __future__ import annotations

ALL_OPERATIONS = frozenset({"chat:use", "agent:create", "kb:create", "settings:manage"})

AGENT_DATA = "AtlasAgent"
KNOWLEDGE_DATA = "AtlasKnowledgeBase"
DATA_TYPE_CODES: tuple[str, ...] = (AGENT_DATA, KNOWLEDGE_DATA)
