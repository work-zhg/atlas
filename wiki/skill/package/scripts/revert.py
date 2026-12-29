from __future__ import annotations

import argparse
import sys

sys.dont_write_bytecode = True

from wikiskill.reverting import Reverting  # noqa: E402
from wikiskill.stop import main  # noqa: E402
from wikiskill.workcopy import WorkCopy  # noqa: E402


def run() -> str:
    parser = argparse.ArgumentParser(description="撤销一次修改，在 open.py 打印的目录里运行")
    parser.add_argument("commit", help="提交号")
    parser.add_argument("--source", help="依据的资料名称")
    parser.add_argument("--dir", help="项目目录，默认是当前目录")
    asked = parser.parse_args()
    return Reverting(WorkCopy.here(asked.dir), asked.commit, asked.source).run()


if __name__ == "__main__":
    sys.exit(main(run))
