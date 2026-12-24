"""CLI 智能体的类型：每种 CLI 怎么接平台的模型、配置目录用哪个环境变量
（c4-model/agent/sandbox/code-sandbox-session-pod.html）。

加一种 CLI：写一个 CliAdapter 登记进 _ADAPTERS，再在系统参数 cli.default_adapters 里配它的适配器
命令。没登记的类型保存智能体时就拒绝 —— 否则能建、能保存，跑起来却没有模型，只能从 CLI 自己的
报错里倒查。
"""

from __future__ import annotations

from typing import NamedTuple, Protocol

__all__ = ["CliAdapter", "CliModel", "UnknownCli", "cli_adapter"]


class CliModel(NamedTuple):
    """经模型网关时交给 CLI 的模型接入。

    ★ 只有网关地址、主体 Key 和模型名：供应商 Key 不进 Pod。
    """

    base_url: str
    key: str
    model: str
    #: CLI 做标题这类旁路工作的轻量模型：也要指向主体有权的模型
    small_model: str
    #: 只作用量归属参考的请求头（会话级：使用者、Agent）
    headers: dict[str, str]
    #: False = 让 CLI 关掉提示词缓存（不发 cache_control）：智能体关了它
    prompt_cache: bool = True


class UnknownCli(Exception):
    """没有登记的 CLI 类型。"""


class CliAdapter(Protocol):
    @property
    def cli_type(self) -> str: ...

    @property
    def config_dir_env(self) -> str:
        """CLI 从哪个环境变量认自己的配置目录（会话记录、技能都在里面）。"""
        ...

    @property
    def model_key_env(self) -> str:
        """模型的 Key 放在哪个环境变量里给它。"""
        ...

    def model_env(self, model: CliModel) -> dict[str, str]:
        """模型接入写成它认的环境变量。不含 Key：Key 由拉起脚本单独放，不进命令的参数。"""
        ...


class ClaudeCode:
    """★ 只会 Anthropic Messages：线路是别的格式由网关转换，任何已分配的模型都能用。"""

    cli_type = "claude-code"
    config_dir_env = "CLAUDE_CONFIG_DIR"
    model_key_env = "ANTHROPIC_AUTH_TOKEN"

    def model_env(self, model: CliModel) -> dict[str, str]:
        env = {
            "ANTHROPIC_BASE_URL": model.base_url,
            "ANTHROPIC_MODEL": model.model,
            "ANTHROPIC_SMALL_FAST_MODEL": model.small_model,
            # ★ 按别名（sonnet / opus / haiku、SubAgent）找模型，不只看上面两个：不指的话它会用
            #   内置的模型名，网关目录里没有，被拒（doc/model-design.html §8.1）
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
