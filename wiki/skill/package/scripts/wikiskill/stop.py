from __future__ import annotations

import sys
from collections.abc import Callable

__all__ = ["Stop", "main"]


class Stop(Exception):
    pass


def main(run: Callable[[], str]) -> int:
    try:
        print(run())
    except Stop as exc:
        print(exc)
        return 1
    except FileNotFoundError as exc:
        print(f"沙箱里缺少需要的程序或文件：{exc.filename}", file=sys.stderr)
        return 1
    return 0
