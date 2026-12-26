"""The start of the command. Loading the rest takes a second or two, and Ctrl+C may come in that time."""

import os
import sys


def start() -> None:
    try:
        from house_call.cli import run
    except KeyboardInterrupt:
        print("house-call: Stopped.", file=sys.stderr, flush=True)
        os._exit(2)
    run()


if __name__ == "__main__":
    start()
