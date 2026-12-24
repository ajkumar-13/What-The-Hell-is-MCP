"""What does PYTHONUNBUFFERED=1 change in a container? (Post 21, Section 2)

In a container, both standard streams are pipes and not a terminal. This
script starts a small Python program twice with pipes for both streams: first
without the variable, then with it, as in the Dockerfile. The program reports
how it buffers each stream, prints one line, logs one line, and then ends with
os._exit(1). That skips every clean-up, like a process that is killed.

Look at which of the two lines arrives in each run.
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
