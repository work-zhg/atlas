from __future__ import annotations

import argparse
import sys

sys.dont_write_bytecode = True

from wikiskill.saving import Asked, Saving  # noqa: E402
from wikiskill.stop import main  # noqa: E402
from wikiskill.workcopy import WorkCopy  # noqa: E402


def run() -> str:
    parser = argparse.ArgumentParser(description="提交并推送改动，在 open.py 打印的目录里运行")
    parser.add_argument("--message", required=True, help="改了什么，一句话")
    parser.add_argument(
        "--only", nargs="+", default=[], help="用户引用的文件或文件夹；引用的是整个项目就不写"
    )
    parser.add_argument("--source", help="依据的资料名称")
    parser.add_argument(
        "--allow-loss", action="store_true", help="用户要求删掉图表、图片、批注时才加"
    )
    parser.add_argument("--dir", help="项目目录，默认是当前目录")
    asked = parser.parse_args()
    what = Asked(asked.message, asked.only, asked.source, asked.allow_loss)
    return Saving(WorkCopy.here(asked.dir), what).run()


if __name__ == "__main__":
    sys.exit(main(run))
