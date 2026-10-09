"""Post 21, section 2: what PYTHONUNBUFFERED=1 changes in a container.

Run from the series root:
    uv run python posts/21-deploying/snippets/buffering.py

In a container both standard streams are pipes, not a terminal. This script
starts a child Python with its streams piped, twice: without PYTHONUNBUFFERED
and with PYTHONUNBUFFERED=1, the setting the Dockerfile in code/21-deploy
uses. The child reports how each stream is buffered, writes one line to
standard output with print() and one to standard error through logging, then
dies with os._exit(1), which skips every flush the way a killed process does.
The script prints what reached each pipe.
"""

from __future__ import annotations

import os
import subprocess
import sys

CHILD = r"""
import logging, os, sys
logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s %(message)s")
sys.stderr.write(f"stdout line_buffering={sys.stdout.line_buffering} write_through={sys.stdout.write_through}; "
                 f"stderr line_buffering={sys.stderr.line_buffering}\n")
print("print() to stdout, just before the crash")
logging.info("logging to stderr, just before the crash")
os._exit(1)
"""


def run(label: str, unbuffered: bool) -> None:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUNBUFFERED"}
    if unbuffered:
        env["PYTHONUNBUFFERED"] = "1"
    child = subprocess.run([sys.executable, "-c", CHILD], capture_output=True, text=True, env=env, timeout=60)
    print(f"== {label} (exit code {child.returncode}) ==")
    print(f"stdout pipe: {child.stdout.strip() or '(nothing)'}")
    for line in child.stderr.strip().splitlines():
        print(f"stderr pipe: {line}")
    print()


if __name__ == "__main__":
    print(f"Python {sys.version.split()[0]}")
    print()
    run("PYTHONUNBUFFERED unset", unbuffered=False)
    run("PYTHONUNBUFFERED=1", unbuffered=True)
