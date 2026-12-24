"""Post 17, section 3: what a host sees when Chromium cannot be launched.

The script plays the client. It starts itself a second time with `--serve`, a flag
for its own use, and that copy is the stdio server. It sends one `server/discover`
request and prints what comes back: nothing on standard output, and the reason on
standard error.

The server is the project's own, with a stand-in for the browser whose `start()`
raises `BrowserUnavailable`, as the real one does when the browser is missing. No
browser is launched. The server exits by itself, and after 60 seconds the client
would stop it.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in the projects
ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "posts" / "17-research-browser" / "snippets" / "project" / "research-browser"

sys.path[:0] = [str(PROJECT / "src")]

REQUEST = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "server/discover",
    "params": {
        "_meta": {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientCapabilities": {},
        }
    },
}


def serve() -> None:
    import research_browser
    from research_browser.browser import BrowserUnavailable, browser

    class NoBinaryFetcher:
        """Stands in for PlaywrightFetcher on a machine without the browser binary."""

        name = "no-binary"

        async def start(self) -> None:
            raise BrowserUnavailable(
                "could not launch Chromium (stand-in for PlaywrightFetcher.start(); "
                "the real message names `playwright install chromium`)"
            )

        async def close(self) -> None:
            pass

    browser._factory = lambda: NoBinaryFetcher()
    research_browser.mcp.run()


def main() -> None:
    child = subprocess.Popen(
        [sys.executable, __file__, "--serve"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        out, err = child.communicate(json.dumps(REQUEST) + "\n", timeout=60)
    except subprocess.TimeoutExpired:
        child.kill()
        out, err = child.communicate()
        print("the server did not exit within 60 seconds and was killed")
    lines = [line.strip(" |") for line in err.splitlines() if line.strip(" |+-")]
    raised = next((line for line in reversed(lines) if "BrowserUnavailable:" in line), "(none)")
    print("one server/discover request to a stdio server whose browser cannot launch")
    print(f"   exit status:     {child.returncode}")
    print(f"   standard output: {out!r}")
    print(f"   standard error ends with the traceback of: {raised}")


if __name__ == "__main__":
    if "--serve" in sys.argv:
        serve()
    else:
        main()
