"""粗估 token：模型没有返回实际用量时用（上下文预算、大结果外置、读文件一页的上限）。

★ 英文和中文分开折算。一个 token 大约是 4 个英文字母，但只有 1～2 个汉字；原先统一按 2.5 个字符
  一个 token 算，中文少算将近一半：实际已经超出 32K 的窗口，估出来还没到压缩档，模型直接报超长。
★ 只是粗估、偏保守：各家分词器不同，准确的数以模型返回的用量为准（context/budget.py 的 TokenMeter）。
"""

from __future__ import annotations

__all__ = ["ASCII_CHARS_PER_TOKEN", "WIDE_CHARS_PER_TOKEN", "chars_for", "estimate_text", "weigh"]

#: ASCII 字符（英文、代码、JSON）：正文约 4 个一个 token，代码和 JSON 更密，取偏保守的 2.5
ASCII_CHARS_PER_TOKEN = 2.5
#: 其余字符（中文、日文、韩文等）：qwen 上实测 8.2K 个汉字约 6.8K token
WIDE_CHARS_PER_TOKEN = 1.25


def weigh(text: str, *, ascii_chars: float = ASCII_CHARS_PER_TOKEN) -> float:
    """这段文本大约多少 token，不取整（一批消息先加起来再取整）。"""
    if text.isascii():
        return len(text) / ascii_chars
    narrow = len(text.encode("ascii", "ignore"))
    return narrow / ascii_chars + (len(text) - narrow) / WIDE_CHARS_PER_TOKEN


def estimate_text(text: str) -> int:
    return int(weigh(text))


def chars_for(text: str, tokens: int, *, ascii_chars: float = ASCII_CHARS_PER_TOKEN) -> int:
    """tokens 个 token 在这段文本里大约是多少个字符（按整段的中英文比例折算）：截断时用。"""
    if text.isascii():
        return int(tokens * ascii_chars)
    return int(tokens * len(text) / weigh(text, ascii_chars=ascii_chars))
