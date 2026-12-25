from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from ..shared.kernel import Format

__all__ = ["PROVIDERS", "AuthStyle", "ProviderSpec"]


class AuthStyle(StrEnum):
    BEARER = "bearer"
    X_API_KEY = "x_api_key"
    API_KEY_HEADER = "api_key_header"
    GOOG_API_KEY = "goog_api_key"


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    display_name: str
    formats: tuple[Format, ...]
    endpoints: Mapping[Format, str] = field(default_factory=dict)
    auth: Mapping[Format, AuthStyle] = field(default_factory=dict)
    balance_url: str | None = None
    balance_path: str | None = None
    list_models: bool = True
    model_hint: str = ""
    key_optional: bool = False
    overseas: bool = False
    param_style: str = "standard"

    def auth_style(self, fmt: Format) -> AuthStyle:
        return self.auth.get(fmt, AuthStyle.BEARER)

    @property
    def needs_endpoint(self) -> bool:
        return not any(self.endpoints.get(f) for f in self.formats)


_A, _O, _G = Format.ANTHROPIC, Format.OPENAI, Format.GOOGLE

PROVIDERS: dict[str, ProviderSpec] = {
    s.name: s
    for s in (
        ProviderSpec(
            "deepseek",
            "DeepSeek",
            (_A, _O),
            {_A: "https://api.deepseek.com/anthropic", _O: "https://api.deepseek.com"},
            balance_url="https://api.deepseek.com/user/balance",
            balance_path="balance_infos.0.total_balance",
        ),
        ProviderSpec(
            "anthropic",
            "Anthropic",
            (_A,),
            {_A: "https://api.anthropic.com"},
            {_A: AuthStyle.X_API_KEY},
            overseas=True,
        ),
        ProviderSpec("openai", "OpenAI", (_O,), {_O: "https://api.openai.com/v1"}, overseas=True),
        ProviderSpec(
            "gemini",
            "Google Gemini",
            (_G,),
            {_G: "https://generativelanguage.googleapis.com/v1beta"},
            {_G: AuthStyle.GOOG_API_KEY},
            overseas=True,
        ),
        ProviderSpec(
            "azure",
            "Azure OpenAI",
            (_O,),
            {_O: ""},
            {_O: AuthStyle.API_KEY_HEADER},
            model_hint=(
                "地址填 https://<资源名>.openai.azure.com/openai/deployments/{model}"
                "?api-version=<API 版本>，上游模型名填部署名"
            ),
        ),
        ProviderSpec(
            "dashscope",
            "通义千问（百炼）",
            (_O,),
            {_O: "https://dashscope.aliyuncs.com/compatible-mode/v1"},
            param_style="qwen",
        ),
        ProviderSpec(
            "volcengine",
            "火山方舟",
            (_O,),
            {_O: "https://ark.cn-beijing.volces.com/api/v3"},
            list_models=False,
            model_hint="火山方舟按接入点调用：上游模型名填接入点 ID（ep-…）",
        ),
        ProviderSpec(
            "moonshot",
            "Moonshot（Kimi）",
            (_O, _A),
            {_O: "https://api.moonshot.cn/v1", _A: "https://api.moonshot.cn/anthropic"},
            balance_url="https://api.moonshot.cn/v1/users/me/balance",
            balance_path="data.available_balance",
        ),
        ProviderSpec(
            "minimax",
            "MiniMax",
            (_A, _O),
            {_A: "https://api.minimax.cn/anthropic", _O: "https://api.minimax.cn/v1"},
            list_models=False,
            model_hint="国内站；国际站是 https://api.minimax.io/anthropic",
        ),
        ProviderSpec(
            "zhipu",
            "智谱 GLM",
            (_O, _A),
            {
                _O: "https://open.bigmodel.cn/api/paas/v4",
                _A: "https://open.bigmodel.cn/api/anthropic",
            },
        ),
        ProviderSpec(
            "siliconflow",
            "硅基流动",
            (_O,),
            {_O: "https://api.siliconflow.cn/v1"},
            balance_url="https://api.siliconflow.cn/v1/user/info",
            balance_path="data.totalBalance",
        ),
        ProviderSpec("vllm", "vLLM 自部署", (_O,), {_O: ""}, key_optional=True),
        ProviderSpec("custom_openai", "其他（OpenAI 兼容）", (_O,), {_O: ""}),
        ProviderSpec(
            "custom_anthropic", "其他（Anthropic 兼容）", (_A,), {_A: ""}, list_models=False
        ),
    )
}
