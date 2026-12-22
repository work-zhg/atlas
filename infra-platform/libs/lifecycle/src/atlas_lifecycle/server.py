"""serve：起 uvicorn。各服务统一一处写停机参数。"""

from __future__ import annotations

from typing import Any

__all__ = ["GRACEFUL_S", "serve"]

#: 停机时最多等手上的请求多久。K8s 默认宽限期 30 秒 = 摘流 5 秒 + 这里 20 秒 + 收尾 5 秒。
#: ★ 有更长请求的服务（模型网关的流式回答、MCP 网关的工具调用）自己给更大的值，
#:   部署清单里的 terminationGracePeriodSeconds 也要跟着加
GRACEFUL_S = 20


def serve(app: Any, *, host: str, port: int, graceful_s: int = GRACEFUL_S, **options: Any) -> None:
    """★ uvicorn 默认没有上限：有一个请求迟迟不结束，lifespan 的收尾（交接、写完队列、
    关连接）就一直轮不到，最后被 K8s 强杀。"""
    import uvicorn

    uvicorn.run(app, host=host, port=port, timeout_graceful_shutdown=graceful_s, **options)
