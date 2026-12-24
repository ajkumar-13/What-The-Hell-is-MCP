"""Entry point.

    python -m research_browser                 # stdio, what a desktop host spawns
    python -m research_browser --http          # Streamable HTTP on 127.0.0.1:8000

`mcp.run()` is synchronous and takes the transport as its first argument;
stdio is the default.
"""

from __future__ import annotations

import argparse

from . import mcp
from .summarize import active_summarizer


def main() -> None:
    parser = argparse.ArgumentParser(prog="research-browser")
    parser.add_argument(
        "--http",
        action="store_true",
        help="serve over Streamable HTTP instead of stdio",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    # Choose the summariser now. A misspelt setting should stop the operator at
    # the start, not a user at the first call.
    try:
        active_summarizer()
    except ValueError as exc:
        parser.error(str(exc))

    if args.http:
        # Bind to loopback by default. This server drives a real browser and
        # will fetch any URL it is given; exposing it on 0.0.0.0 hands that
        # capability to anything on the network.
        mcp.run("streamable-http", host=args.host, port=args.port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
