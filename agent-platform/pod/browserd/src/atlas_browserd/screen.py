from __future__ import annotations

import asyncio
import fcntl
import os
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .clipboard import Clipboard
from .paths import DISPLAY, Paths
from .screens import SLOT_H, SLOT_W, Slot

__all__ = [
    "COMMANDS",
    "BlockCapture",
    "CoordinateMap",
    "InputQueue",
    "OutOfBlock",
    "ScreenAction",
    "ScreenDesk",
    "Shot",
    "XInput",
]

SHOT_W = 1280
SHOT_H = SLOT_H * SHOT_W // SLOT_W
SETTLE_S = 0.8
NAVIGATE_SETTLE_S = 2.5
KEY_GAP_S = 0.2
PASTE_SETTLE_S = 0.5
COMMANDS = frozenset(
    {"look", "tap", "double-tap", "drag", "scroll", "key", "paste", "copy-page", "go"}
)
_KEY_ALIAS = {
    "enter": "Return",
    "return": "Return",
    "esc": "Escape",
    "escape": "Escape",
    "tab": "Tab",
    "backspace": "BackSpace",
    "delete": "Delete",
    "space": "space",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "arrowup": "Up",
    "arrowdown": "Down",
    "arrowleft": "Left",
    "arrowright": "Right",
    "pageup": "Prior",
    "pagedown": "Next",
    "home": "Home",
    "end": "End",
    "control": "ctrl",
    "cmd": "ctrl",
    "meta": "ctrl",
    "command": "ctrl",
}


class OutOfBlock(ValueError):
    pass


@dataclass(frozen=True)
class CoordinateMap:
    slot: Slot
    shot_w: int = SHOT_W
    shot_h: int = SHOT_H

    @property
    def scale(self) -> float:
        return SLOT_W / self.shot_w

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        if not (0 <= x < self.shot_w and 0 <= y < self.shot_h):
            raise OutOfBlock(
                f"坐标 ({x:g}, {y:g}) 不在截图里（宽 {self.shot_w}、高 {self.shot_h}）："
                "按最近一张截图报坐标"
            )
        return self.slot.left + round(x * self.scale), round(y * self.scale)


@dataclass(frozen=True)
class ScreenAction:
    kind: Literal["tap", "double-tap", "drag", "scroll", "key", "paste", "go"]
    at: tuple[float, float] | None = None
    to: tuple[float, float] | None = None
    text: str = ""
    times: int = 1

    @classmethod
    def parse(cls, args: list[str]) -> ScreenAction:
        name, rest = args[0], args[1:]
        if name in ("tap", "double-tap"):
            x, y = _numbers(rest, 2, f"browser {name} <x> <y>")
            return cls(name, at=(x, y))  # type: ignore[arg-type]
        if name == "drag":
            x1, y1, x2, y2 = _numbers(rest, 4, "browser drag <x1> <y1> <x2> <y2>")
            return cls("drag", at=(x1, y1), to=(x2, y2))
        if name == "scroll":
            usage = "browser scroll <x> <y> <up|down|left|right> [次数]"
            if len(rest) not in (3, 4) or rest[2] not in ("up", "down", "left", "right"):
                raise ValueError(f"用法：{usage}")
            x, y = _numbers(rest[:2], 2, usage)
            times = int(rest[3]) if len(rest) == 4 and rest[3].isdigit() else 5
            return cls("scroll", at=(x, y), text=rest[2], times=max(1, min(times, 30)))
        if name == "key":
            if len(rest) != 1 or not rest[0].strip():
                raise ValueError("用法：browser key <键>（如 Enter、Tab、ctrl+a）")
            return cls("key", text=_key(rest[0]))
        if name in ("paste", "go"):
            text = " ".join(rest)
            if not text:
                usage = "browser paste <文字>" if name == "paste" else "browser go <网址>"
                raise ValueError(f"用法：{usage}")
            return cls(name, text=text)  # type: ignore[arg-type]
        raise ValueError(f"不认识的动作：{name}")


def _numbers(raw: list[str], n: int, usage: str) -> list[float]:
    if len(raw) != n:
        raise ValueError(f"用法：{usage}")
    try:
        return [float(v.strip("(),")) for v in raw]
    except ValueError as exc:
        raise ValueError(f"坐标要是数字。用法：{usage}") from exc


def _key(raw: str) -> str:
    parts = [p.strip() for p in raw.replace(" ", "").split("+") if p.strip()]
    return "+".join(_KEY_ALIAS.get(p.lower(), p) for p in parts)


class XInput:
    def __init__(self, display: str = DISPLAY) -> None:
        self._env = {**os.environ, "DISPLAY": display}

    def click(self, x: int, y: int, *, repeat: int = 1) -> None:
        self._move(x, y)
        self._run("click", "--repeat", str(repeat), "--delay", "80", "1")

    def drag(self, a: tuple[int, int], b: tuple[int, int], *, steps: int = 12) -> None:
        self._move(*a)
        self._run("mousedown", "1")
        at = a
        for i in range(1, steps + 1):
            step = (a[0] + (b[0] - a[0]) * i // steps, a[1] + (b[1] - a[1]) * i // steps)
            if step != at:
                self._run("mousemove", "--sync", str(step[0]), str(step[1]))
                at = step
            time.sleep(0.02)
        self._run("mouseup", "1")

    def scroll(self, x: int, y: int, direction: str, times: int) -> None:
        button = {"up": "4", "down": "5", "left": "6", "right": "7"}[direction]
        self._move(x, y)
        self._run("click", "--repeat", str(times), "--delay", "50", button)

    def keys(self, combo: str) -> None:
        self._run("key", "--clearmodifiers", combo)

    def _move(self, x: int, y: int) -> None:
        if self._pointer() == (x, y):
            return
        self._run("mousemove", "--sync", str(x), str(y))

    def _pointer(self) -> tuple[int, int] | None:
        out = self._run("getmouselocation", "--shell")
        values = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        try:
            return int(values["X"]), int(values["Y"])
        except (KeyError, ValueError):
            return None

    def _run(self, *args: str) -> str:
        try:
            done = subprocess.run(
                ["xdotool", *args], env=self._env, capture_output=True, text=True, timeout=10
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"xdotool {args[0]} 超时（10s 没完成），请重新看一眼再操作") from exc
        if done.returncode != 0:
            raise RuntimeError(f"xdotool {args[0]} 失败：{done.stderr.strip() or done.returncode}")
        return done.stdout


class InputQueue:
    def __init__(self, paths: Paths) -> None:
        self._paths = paths

    @contextmanager
    def turn(self) -> Iterator[None]:
        self._paths.ensure()
        with self._paths.input_lock.open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield


@dataclass(frozen=True)
class Shot:
    path: Path
    width: int
    height: int


class BlockCapture:
    def __init__(self, display: str = DISPLAY) -> None:
        self._display = display

    def capture(self, slot: Slot, out: Path) -> Shot:
        from PIL import ImageGrab

        box = (slot.left, 0, slot.left + SLOT_W, SLOT_H)
        image = ImageGrab.grab(bbox=box, xdisplay=self._display)
        image = image.convert("RGB").resize((SHOT_W, SHOT_H))
        out.parent.mkdir(parents=True, exist_ok=True)
        image.save(out, format="PNG", optimize=True)
        return Shot(out, SHOT_W, SHOT_H)


class ScreenDesk:
    def __init__(
        self,
        paths: Paths,
        *,
        target: str,
        slot: Slot,
        out: Path,
        xinput: XInput | None = None,
        capture: BlockCapture | None = None,
    ) -> None:
        self._paths = paths
        self._target = target
        self._slot = slot
        self._out = out
        self._map = CoordinateMap(slot)
        self._x = xinput or XInput()
        self._capture = capture or BlockCapture()
        self._queue = InputQueue(paths)

    def run(self, args: list[str]) -> str:
        name = args[0]
        if name == "look":
            return self._look_text(self.look())
        if name == "copy-page":
            return self.copy_page()
        action = ScreenAction.parse(args)
        shot = self.act(action)
        return f"{_done(action)}\n{self._look_text(shot)}"

    def look(self) -> Shot:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        return self._capture.capture(self._slot, self._out / f"look-{stamp}-{os.getpid()}.png")

    def _look_text(self, shot: Shot) -> str:
        return (
            f"截图：{shot.path}（{shot.width}×{shot.height}，坐标按这张图报；用读文件的工具看它）"
        )

    def act(self, action: ScreenAction) -> Shot:
        at = self._map.to_screen(*action.at) if action.at is not None else None
        to = self._map.to_screen(*action.to) if action.to is not None else None
        with self._queue.turn():
            self._front()
            match action.kind:
                case "tap":
                    assert at is not None
                    self._x.click(*at)
                case "double-tap":
                    assert at is not None
                    self._x.click(*at, repeat=2)
                case "drag":
                    assert at is not None and to is not None
                    self._x.drag(at, to)
                case "scroll":
                    assert at is not None
                    self._x.scroll(*at, action.text, action.times)
                case "key":
                    self._x.keys(action.text)
                case "paste":
                    Clipboard.set(action.text)
                    self._x.keys("ctrl+v")
                case "go":
                    Clipboard.set(action.text)
                    self._x.keys("ctrl+l")
                    time.sleep(KEY_GAP_S)
                    self._x.keys("ctrl+a")
                    self._x.keys("ctrl+v")
                    time.sleep(PASTE_SETTLE_S)
                    self._x.keys("Return")
            time.sleep(NAVIGATE_SETTLE_S if action.kind == "go" else SETTLE_S)
            return self.look()

    def copy_page(self) -> str:
        with self._queue.turn():
            self._front()
            Clipboard.set("")
            self._x.keys("ctrl+a")
            self._x.keys("ctrl+c")
            time.sleep(0.3)
            text = Clipboard.get()
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = self._out / f"page-{stamp}-{os.getpid()}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if not text.strip():
            return (
                f"没有复制到文字（写在 {path}）：焦点可能在输入框里，"
                "先点一下页面空白处再 copy-page；或者看截图"
            )
        head = text if len(text) <= 8000 else text[:8000] + "\n……（后面还有，读文件看全文）"
        return f"整页文字 {len(text)} 字，全文在 {path}：\n{head}"

    def _front(self) -> None:
        from .rawcdp import browser_session

        async def front() -> None:
            async with browser_session() as windows:
                await windows.activate(self._target)

        asyncio.run(front())
        time.sleep(0.15)


def _done(action: ScreenAction) -> str:
    match action.kind:
        case "tap":
            return f"已点击 {_xy(action.at)}。"
        case "double-tap":
            return f"已双击 {_xy(action.at)}。"
        case "drag":
            return f"已从 {_xy(action.at)} 拖到 {_xy(action.to)}。"
        case "scroll":
            return f"已在 {_xy(action.at)} 向{_DIR[action.text]}滚动 {action.times} 格。"
        case "key":
            return f"已按 {action.text}。"
        case "paste":
            return f"已粘贴 {len(action.text)} 个字。"
        case "go":
            return f"已在地址栏打开 {action.text}。"
    return "已执行。"


_DIR = {"up": "上", "down": "下", "left": "左", "right": "右"}


def _xy(at: tuple[float, float] | None) -> str:
    return f"({at[0]:g}, {at[1]:g})" if at is not None else "?"
