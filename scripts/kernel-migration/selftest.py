#!/usr/bin/env python3
"""Run the helper regression tests and the cross-repo tooling consistency check."""
import subprocess
import sys
from pathlib import Path

from common import root


def main():
    repo = root()
    tests = repo / "scripts/kernel-migration/tests"
    r = subprocess.run([sys.executable, "-m", "unittest", "discover",
                        "-s", str(tests), "-p", "test_*.py", "-v"], cwd=repo)
    if r.returncode:
        return r.returncode
    r = subprocess.run([sys.executable,
                        "scripts/kernel-migration/check_tooling.py"], cwd=repo)
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
