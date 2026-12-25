from __future__ import annotations

from atlas_agent.executor.run_models import default_model_builder
from atlas_agent.settings import get_settings
from atlas_engine.contracts.spec import ModelSpec


def test_anthropic_client_gets_request_timeout() -> None:
    m = default_model_builder(
        ModelSpec(model="deepseek-chat", provider="anthropic"), base_url="http://x", api_key="k"
    )
    assert m.default_request_timeout == get_settings().model_timeout_s
    assert m.max_retries == 3
