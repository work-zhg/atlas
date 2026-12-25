from dataclasses import dataclass

__all__ = ["SkillRef"]


@dataclass(frozen=True)
class SkillRef:
    name: str
    description: str
    path: str
