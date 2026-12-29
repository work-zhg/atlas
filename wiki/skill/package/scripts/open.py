from __future__ import annotations

import argparse
import os
import sys

sys.dont_write_bytecode = True

from wikiskill.opening import Opening  # noqa: E402
from wikiskill.stop import main  # noqa: E402
from wikiskill.workcopy import State, WorkCopy  # noqa: E402


def run() -> str:
    parser = argparse.ArgumentParser(description="拉取一个 Wiki 项目，已经拉过就更新到最新")
    parser.add_argument("url", help="仓库地址")
    parser.add_argument("branch", help="分支")
    parser.add_argument("--project", required=True, help="项目编号")
    parser.add_argument("--author", required=True, help="作者：名称 <邮箱>")
    parser.add_argument("--agent", help="智能体的名称，默认是当前智能体")
    parser.add_argument("--file", action="append", default=[], help="要用到的文件，可以写多次")
    parser.add_argument("--discard", action="store_true", help="丢掉还没保存的改动")
    asked = parser.parse_args()
    agent = asked.agent or os.environ.get("ATLAS_AGENT_NAME") or ""
    state = State(asked.url, asked.branch, asked.project, asked.author, agent)
    _ = state.person
    return Opening(WorkCopy.open(state), files=asked.file, discard=asked.discard).run()


if __name__ == "__main__":
    sys.exit(main(run))
