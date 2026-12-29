from __future__ import annotations

import json
import sys

from .company import Company, close_company, open_company
from .config import Config
from .staff import dismiss, hire

USAGE = """用法：
  python -m atlas_itest open <标签> <企业代码> <管理员叫什么> <企业名> <能用的应用编码，逗号分隔>
  python -m atlas_itest close <标签>
  python -m atlas_itest hire <账号开头>
  python -m atlas_itest dismiss"""


def main(args: list[str]) -> int:
    config = Config.load()
    match args:
        case ["open", label, code, who, name, apps]:
            company = open_company(config, label, code, who, name, apps.split(","))
            print(f"{company.code} {company.id}")
            return 0
        case ["close", label]:
            done = close_company(config, Company.load(config.company_file(label)))
            print(json.dumps(done, ensure_ascii=False, indent=1))
            return 0 if done["status"] == "DONE" else 1
        case ["hire", mark]:
            print(" ".join(p.account for p in hire(config, mark).people.values()))
            return 0
        case ["dismiss"]:
            print(" ".join(dismiss(config)))
            return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
