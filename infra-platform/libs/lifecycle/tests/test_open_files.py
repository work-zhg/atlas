from __future__ import annotations

import subprocess
import sys

_SCRIPT = """
import resource
from atlas_lifecycle import raise_open_files
resource.setrlimit(resource.RLIMIT_NOFILE, (256, 512))
print(raise_open_files(), resource.getrlimit(resource.RLIMIT_NOFILE)[0], raise_open_files(300))
"""


def test_the_process_may_open_as_many_files_as_the_system_allows() -> None:
    out = subprocess.run(
        [sys.executable, "-c", _SCRIPT], capture_output=True, text=True, check=True
    )
    assert out.stdout.split() == ["512", "512", "512"]
