from __future__ import annotations

import os
import subprocess

from .paths import DISPLAY

__all__ = ["Clipboard"]

_XCLIP = ["xclip", "-selection", "clipboard"]
_TIMEOUT_S = 5


class Clipboard:
    @staticmethod
    def _env() -> dict[str, str]:
        return {**os.environ, "DISPLAY": DISPLAY}

    @staticmethod
    def set(text: str) -> None:
        subprocess.run(
            [*_XCLIP, "-i"],
            input=text.encode(),
            env=Clipboard._env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=_TIMEOUT_S,
            check=True,
        )

    @staticmethod
    def get() -> str:
        done = subprocess.run(
            [*_XCLIP, "-o"],
            env=Clipboard._env(),
            capture_output=True,
            timeout=_TIMEOUT_S,
            check=False,
        )
        return done.stdout.decode(errors="replace") if done.returncode == 0 else ""
