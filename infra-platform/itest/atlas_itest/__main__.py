from __future__ import annotations

import json
import sys

from .company import close_company
from .config import Config


def main() -> int:
    if sys.argv[1:] != ["close"]:
        print("用法：python -m atlas_itest close", file=sys.stderr)
        return 2
    done = close_company(Config.load())
    print(json.dumps(done, ensure_ascii=False, indent=1))
    return 0 if done["status"] == "DONE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
