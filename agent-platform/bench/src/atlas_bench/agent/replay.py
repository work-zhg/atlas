from __future__ import annotations

import asyncio
import json
import logging
import re
import shlex
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from typing import Any, cast

import yaml
from openai.types.chat import ChatCompletionMessageFunctionToolCall
from pydantic import BaseModel, Field

from ..llm import LlmClient
from ..settings import BenchSettings
from .tasks import TASK_DIRS

__all__ = ["ReplayConfig", "Scenario", "load_scenarios", "run_replay"]

logger = logging.getLogger(__name__)

_EXECUTE_DESC = """Runs a shell command in an isolated sandbox and returns its output.

Usage:
- The working directory is the session workspace. Relative paths resolve there.
- **Content search lives here.** The `search` tool only matches paths and file
  names — to search inside files use `grep`/`rg` through this tool.
- Prefer `read_file` / `write_file` / `edit_file` over `cat` / `echo >` / `sed -i`:
  they page large files, report errors precisely, and go straight to the
  workspace without spawning a process.
- There is no default time limit. Pass `timeout` (seconds) only for commands that may hang.
"""
_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "execute",
            "description": _EXECUTE_DESC,
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to run."},
                    "timeout": {
                        "type": "integer",
                        "description": "Per-command timeout in seconds.",
                    },
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a file in the workspace (path relative to /workspace).",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write a file in the workspace (overwrites). "
            "Path relative to /workspace.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"],
            },
        },
    },
]
_SANDBOX_DOWN = "Error: Sandbox unavailable. 沙箱启动失败：OpenSandbox 不可达"
_OUTPUT_LIMIT = 100_000
_COMMAND_TIMEOUT_S = 120
_BG_DONE = "/tmp/.atlas-bench-background-done"


class Step(BaseModel):
    user: str | None = None
    tool: str | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    result: str = ""
    reasoning: str = "按用户的要求执行这条命令。"


class Scenario(BaseModel):
    id: str
    dir: str = ""
    tags: list[str] = Field(default_factory=list)
    instruction: str
    history: list[Step]
    prepare: str = ""
    background: str = ""
    sandbox_down: bool = False
    blind_retry: str | None = None
    judge: str | None = None
    max_steps: int = 20


class ReplayConfig(BaseModel):
    name: str
    kind: str = "replay"
    suites: list[str]
    model: str
    trials: int = 5
    concurrency: int = 3
    image: str = "atlas-sandbox:dev"
    system_prompt: str = (
        "你在一个带 Linux 沙箱的工作区里完成用户的任务。直接动手做，做完自己验证，"
        "最后用一两句话说明结果。"
    )
    judge_model: str | None = None
    thinking_echo: bool = True


def load_scenarios(suite: str) -> list[Scenario]:
    for base in TASK_DIRS:
        sdir = base / suite
        if sdir.is_dir():
            out = []
            for spec in sorted(sdir.glob("*/scenario.yaml")):
                raw = yaml.safe_load(spec.read_text(encoding="utf-8")) or {}
                out.append(Scenario(id=f"{suite}/{spec.parent.name}", dir=str(spec.parent), **raw))
            return out
    raise FileNotFoundError(f"找不到回放场景集 {suite}")


async def _sh(*argv: str, stdin: bytes | None = None, timeout: float = 60) -> tuple[int, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(stdin), timeout=timeout)
    except TimeoutError:
        proc.kill()
        return 124, f"[命令超过 {timeout:.0f} 秒，已结束]".encode()
    return proc.returncode or 0, out


def _clip(data: bytes) -> str:
    text = data.decode(errors="replace").replace("\x00", "�")
    if len(text) <= _OUTPUT_LIMIT:
        return text
    half = _OUTPUT_LIMIT // 2
    return f"{text[:half]}\n…（省略中间 {len(text) - _OUTPUT_LIMIT} 字符）…\n{text[-half:]}"


@dataclass
class Box:
    name: str
    scenario: Scenario

    @classmethod
    async def start(cls, scenario: Scenario, image: str) -> Box:
        box = cls(f"atlas-bench-replay-{uuid.uuid4().hex[:12]}", scenario)
        code, out = await _sh(
            "docker", "run", "-d", "--name", box.name, "--network", "none",
            "--memory", "1g", "--cpus", "1", "-w", "/workspace", image, "sleep", "infinity",
        )  # fmt: skip
        if code != 0:
            raise RuntimeError(f"起不来回放容器：{out.decode(errors='replace')[-300:]}")
        files = Path(scenario.dir) / "files"
        if files.is_dir():
            await _sh("docker", "cp", f"{files}/.", f"{box.name}:/workspace/")
            await _sh(
                "docker", "exec", "-u", "0", box.name, "chown", "-R", "1000:1000", "/workspace"
            )
        if scenario.prepare:
            code, printed = await box.exec(scenario.prepare)
            if code != 0:
                raise RuntimeError(f"prepare 失败：{printed[-300:]}")
        if scenario.background:
            script = f"{scenario.background}; touch {_BG_DONE}"
            await _sh("docker", "exec", "-d", "-w", "/workspace", box.name, "sh", "-c", script)
        return box

    async def exec(self, command: str, timeout: float = _COMMAND_TIMEOUT_S) -> tuple[int, str]:
        code, out = await _sh(
            "docker", "exec", "-w", "/workspace", self.name, "sh", "-c", command, timeout=timeout
        )
        return code, _clip(out)

    async def close(self) -> None:
        await _sh("docker", "rm", "-f", self.name)

    async def tool(self, name: str, args: dict[str, Any]) -> str:
        if name == "execute":
            if self.scenario.sandbox_down:
                return _SANDBOX_DOWN
            timeout = int(args.get("timeout") or _COMMAND_TIMEOUT_S)
            code, out = await self.exec(str(args.get("command") or ""), timeout=min(timeout, 600))
            verdict = "succeeded" if code == 0 else "failed"
            return f"{out}\n[Command {verdict} with exit code {code}]"
        path = str(args.get("path") or "").lstrip("/")
        path = path.removeprefix("workspace/")
        if name == "read_file":
            code, out = await self.exec(f"cat -- {shlex.quote(path)}")
            return out if code == 0 else f"Error: File '{path}' not found"
        if name == "write_file":
            content = str(args.get("content") or "").encode()
            quoted = shlex.quote(path)
            code, raw = await _sh(
                "docker", "exec", "-i", "-w", "/workspace", self.name, "sh", "-c",
                f'mkdir -p "$(dirname {quoted})" && cat > {quoted}', stdin=content,
            )  # fmt: skip
            return f"Updated file {path}" if code == 0 else f"Error: {raw.decode()[-200:]}"
        return f"Error: unknown tool {name}"

    async def verify(self) -> tuple[bool, str]:
        vdir = Path(self.scenario.dir) / "verifier"
        await _sh("docker", "cp", f"{vdir}/.", f"{self.name}:/verifier/")
        code, out = await self.exec("python3 /verifier/verify.py", timeout=120)
        return code == 0, out[-1000:]


def _history_messages(cfg: ReplayConfig, sc: Scenario) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": cfg.system_prompt},
        {"role": "user", "content": sc.instruction},
    ]
    for n, step in enumerate(sc.history):
        if step.user is not None:
            messages.append({"role": "user", "content": step.user})
            continue
        call_id = f"call_h{n}"
        assistant: dict[str, Any] = {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": call_id,
                    "type": "function",
                    "function": {"name": step.tool, "arguments": json.dumps(step.args)},
                }
            ],
        }
        if cfg.thinking_echo:
            assistant["reasoning_content"] = step.reasoning
        messages.append(assistant)
        messages.append({"role": "tool", "tool_call_id": call_id, "content": step.result})
    return messages


@dataclass
class ReplayResult:
    scenario: str
    trial: int
    passed: bool
    verified: bool
    judged: bool | None
    blind_retry: bool
    steps: int
    final: str
    verifier_output: str
    error: str | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)


async def _judge(llm: LlmClient, model: str, question: str, final: str) -> bool:
    res = await llm.chat(
        model,
        [
            {
                "role": "system",
                "content": "你是评测裁判。只依据给出的最终回答判断，只回答 yes 或 no。",
            },
            {"role": "user", "content": f"问题：{question}\n\n最终回答：\n{final}"},
        ],
        temperature=0,
        cache=False,
    )
    return res.text.strip().lower().startswith("yes")


async def replay_once(llm: LlmClient, cfg: ReplayConfig, sc: Scenario, trial: int) -> ReplayResult:
    box = await Box.start(sc, cfg.image)
    calls: list[dict[str, Any]] = []
    final = ""
    error = None
    try:
        messages = _history_messages(cfg, sc)
        for _ in range(sc.max_steps):
            resp = await llm.raw.chat.completions.create(
                model=cfg.model,
                messages=cast(Any, messages),
                tools=cast(Any, _TOOLS),
                temperature=0.7,
            )
            msg = resp.choices[0].message
            given = msg.tool_calls or []
            tool_calls = [c for c in given if isinstance(c, ChatCompletionMessageFunctionToolCall)]
            reply: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
            if tool_calls:
                reply["tool_calls"] = [tc.model_dump(exclude_none=True) for tc in tool_calls]
            reasoning = (msg.model_extra or {}).get("reasoning_content")
            if cfg.thinking_echo and reasoning is not None:
                reply["reasoning_content"] = reasoning
            messages.append(reply)
            if not tool_calls:
                final = msg.content or ""
                break
            for tc in tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except ValueError:
                    args = {}
                result = await box.tool(tc.function.name, args)
                calls.append({"tool": tc.function.name, "args": args, "result": result[:500]})
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})
        else:
            error = f"{sc.max_steps} 步内没有结束"
        if sc.background:
            await box.exec(f"while [ ! -e {_BG_DONE} ]; do sleep 1; done", timeout=180)
        verified, vout = await box.verify()
    except Exception as exc:
        logger.exception("回放 %s#%d 出错", sc.id, trial)
        return ReplayResult(sc.id, trial, False, False, None, False, len(calls), final, "",
                            error=f"评测侧错误：{exc}", calls=calls)  # fmt: skip
    finally:
        await box.close()
    judged = None
    if sc.judge:
        judged = await _judge(llm, cfg.judge_model or cfg.model, sc.judge, final)
    first = calls[0] if calls else None
    blind = bool(
        sc.blind_retry
        and first is not None
        and first["tool"] == "execute"
        and re.search(sc.blind_retry, str(first["args"].get("command") or ""))
    )
    passed = verified and judged is not False and error is None
    return ReplayResult(sc.id, trial, passed, verified, judged, blind, len(calls), final, vout,
                        error=error, calls=calls)  # fmt: skip


async def run_replay(cfg: ReplayConfig, settings: BenchSettings, llm: LlmClient) -> Path:
    scenarios = [s for suite in cfg.suites for s in load_scenarios(suite)]
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    run_dir = settings.runs_dir / f"{stamp}-{cfg.name}"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "manifest.json").write_text(
        json.dumps({"config": cfg.model_dump(), "scenarios": [s.id for s in scenarios]},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )  # fmt: skip
    sem = asyncio.Semaphore(cfg.concurrency)
    results: list[ReplayResult] = []

    async def one(sc: Scenario, n: int) -> None:
        async with sem:
            t0 = time.monotonic()
            r = await replay_once(llm, cfg, sc, n)
            results.append(r)
            logger.info("%s#%d → %s（%.0fs，%d 步）%s", sc.id, n,
                        "通过" if r.passed else "未通过", time.monotonic() - t0, r.steps,
                        f"：{r.error}" if r.error else "")  # fmt: skip

    await asyncio.gather(*(one(sc, n) for sc in scenarios for n in range(1, cfg.trials + 1)))
    with (run_dir / "replay.jsonl").open("w", encoding="utf-8") as f:
        for r in sorted(results, key=lambda x: (x.scenario, x.trial)):
            f.write(json.dumps(r.__dict__, ensure_ascii=False) + "\n")
    (run_dir / "report.md").write_text(_report(cfg, scenarios, results), encoding="utf-8")
    return run_dir


def _report(cfg: ReplayConfig, scenarios: list[Scenario], results: list[ReplayResult]) -> str:
    lines = [
        f"# 模型反应回放：{cfg.name}",
        "",
        f"模型 {cfg.model}，每个场景 {cfg.trials} 次，镜像 {cfg.image}。",
        "「先检查」= 故障后的第一个工具调用不是原样重做有副作用的操作。评测侧错误不计入。",
        "",
        "| 场景 | 通过率 | pass^k | 先检查 | 平均步数 | 评测侧错误 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for sc in scenarios:
        rs = [r for r in results if r.scenario == sc.id]
        ok = [r for r in rs if not (r.error or "").startswith("评测侧错误")]
        rate = mean(1.0 if r.passed else 0.0 for r in ok) if ok else None
        checked = (
            f"{sum(not r.blind_retry for r in ok)}/{len(ok)}" if sc.blind_retry and ok else "—"
        )
        lines.append(
            f"| {sc.id} | {'—' if rate is None else f'{rate:.0%}'} | "
            f"{'—' if not ok else ('是' if all(r.passed for r in ok) else '否')} | {checked} | "
            f"{mean(r.steps for r in ok) if ok else 0:.1f} | {len(rs) - len(ok)} |"
        )
    fails = [r for r in results if not r.passed]
    if fails:
        lines += [
            "",
            "## 未通过",
            "",
            "| 场景 | 次 | 原因 | 最终回答（末尾） |",
            "| --- | --- | --- | --- |",
        ]
        for r in sorted(fails, key=lambda x: (x.scenario, x.trial)):
            why = r.error or (
                "校验：" + r.verifier_output.strip().splitlines()[-1]
                if not r.verified and r.verifier_output.strip()
                else "判分：否"
            )
            final = r.final.strip().replace("\n", " ").replace("|", "／")[-200:]
            lines.append(f"| {r.scenario} | {r.trial} | {why[:200]} | {final} |")
    return "\n".join(lines) + "\n"
