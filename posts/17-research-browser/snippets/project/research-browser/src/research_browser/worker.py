"""Extraction in processes of its own.

Post 17. A small page can keep an extractor busy for minutes: a long run of
spaces is enough. Python code that is busy cannot be cancelled, and while it runs
on the event loop, no other call is answered. So the pages go to worker
processes, and a worker whose time is up is ended.

A worker takes more than a second to start, because its libraries are large. So it
stays for the next page, and the lifespan starts the first one in advance. A
worker ends with the server: its standard input closes.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import subprocess
import sys
from asyncio.subprocess import Process
from pathlib import Path

from . import extract
from .extract import Extraction

log = logging.getLogger("research-browser.worker")

# Run as a file and not with `-m`, which would import the whole server first.
SCRIPT = str(Path(extract.__file__))

# An answer is one line, and asyncio's own limit for a line is 64 KiB.
MAX_ANSWER_BYTES = 256 * 1024 * 1024


class ExtractionWorkers:
    """Runs `extract` in other processes, one page at a time in each."""

    def __init__(self) -> None:
        self._idle: list[Process] = []

    async def start(self) -> None:
        self._idle.append(await self._spawn())

    async def stop(self) -> None:
        while self._idle:
            worker = self._idle.pop()
            _end(worker)
            await worker.wait()

    async def run(self, html: str, *, url: str, title: str) -> Extraction:
        worker = await self._take()
        try:
            job = json.dumps({"html": html, "url": url, "title": title})
            worker.stdin.write(job.encode() + b"\n")
            with contextlib.suppress(OSError):  # it has died: there is no answer
                await worker.stdin.drain()
            answer = await worker.stdout.readline()
            if not answer:
                raise RuntimeError("the extractor broke down on this page")
            extraction = Extraction(**json.loads(answer))
        except BaseException:
            # The time limit and a cancelled call also end here. The worker is
            # still busy with the page, so it is of no more use.
            _end(worker)
            raise
        self._idle.append(worker)
        log.info(
            "extracted %s: %d -> %d bytes (%.1f percent smaller, method=%s)",
            url,
            extraction.raw_bytes,
            extraction.clean_bytes,
            extraction.reduction_percent,
            extraction.method,
        )
        return extraction

    async def _take(self) -> Process:
        while self._idle:
            worker = self._idle.pop()
            if worker.returncode is None:
                return worker
        return await self._spawn()

    async def _spawn(self) -> Process:
        # Standard output belongs to the answers here. The server's own one, which
        # carries the protocol under stdio, stays out of the worker's reach.
        return await asyncio.create_subprocess_exec(
            sys.executable,
            SCRIPT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            limit=MAX_ANSWER_BYTES,
        )


def _end(worker: Process) -> None:
    with contextlib.suppress(ProcessLookupError):  # it has ended by itself
        worker.kill()


# Module-level singleton, as in browser.py.
workers = ExtractionWorkers()
