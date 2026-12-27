from __future__ import annotations

from typing import NamedTuple, Protocol

__all__ = ["CliAdapter", "CliImageMissing", "CliModel", "UnknownCli", "cli_adapter"]


class CliModel(NamedTuple):
    base_url: str
    key: str
    model: str
    small_model: str
    headers: dict[str, str]
    prompt_cache: bool = True


class UnknownCli(Exception):
    pass


class CliImageMissing(ValueError):
    def __init__(self) -> None:
        super().__init__(
            "平台还没有配置编程智能体的运行镜像，现在用不了。"
            "请平台运营人员在运营中心的「系统参数」里填写 cli.default_image"
        )


class CliAdapter(Protocol):
    @property
    def cli_type(self) -> str: ...

    @property
    def config_dir_env(self) -> str: ...

    @property
    def model_key_env(self) -> str: ...

    def model_env(self, model: CliModel) -> dict[str, str]: ...


class ClaudeCode:
    cli_type = "claude-code"
    config_dir_env = "CLAUDE_CONFIG_DIR"
    model_key_env = "ANTHROPIC_AUTH_TOKEN"

    def model_env(self, model: CliModel) -> dict[str, str]:
        env = {
            "ANTHROPIC_BASE_URL": model.base_url,
            "ANTHROPIC_MODEL": model.model,
            "ANTHROPIC_SMALL_FAST_MODEL": model.small_model,
            "ANTHROPIC_DEFAULT_SONNET_MODEL": model.model,
            "ANTHROPIC_DEFAULT_OPUS_MODEL": model.model,
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": model.small_model,
            "CLAUDE_CODE_SUBAGENT_MODEL": model.model,
        }
        if not model.prompt_cache:
            env["DISABLE_PROMPT_CACHING"] = "1"
        if model.headers:
            env["ANTHROPIC_CUSTOM_HEADERS"] = "\n".join(
                f"{k}: {v}" for k, v in model.headers.items()
            )
        return env


_ADAPTERS: dict[str, CliAdapter] = {a.cli_type: a for a in (ClaudeCode(),)}


def cli_adapter(cli_type: str) -> CliAdapter:
    found = _ADAPTERS.get(cli_type)
    if found is None:
        raise UnknownCli(f"不支持的 CLI 类型「{cli_type}」，可选：{'、'.join(_ADAPTERS)}")
    return found
