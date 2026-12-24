"""Post 09, Section 10: a small part of the tasks extension, built by hand.

The Python SDK mcp 2.3.0 has no tasks. It does have the hooks for building
them, and this file uses them:

- a server that decides for each request whether to answer with a task;
- the methods tasks/get and tasks/cancel, which the SDK does not know;
- a client that polls a task to its end and hands its caller an ordinary
  CallToolResult.

The slow work is watch_cpu, the tool from post 05's project that measures the
processor once a second. Everything runs in one process, in memory.

Look at the three calls at the end. The same tool on the same server is
answered directly, then as a task, then directly again.

This is a demonstration and not a complete implementation. The store is a
dictionary, and the work runs inside the server's own process, so a restart
loses both. There is no tasks/update, no notification, no expiry, and no check
of who is asking.
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

sys.dont_write_bytecode = True  # leave no cache folders behind
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"))

from mcp import Client  # noqa: E402
from mcp.client import ClientExtension  # noqa: E402
from mcp.client.extension import ClaimContext, ResultClaim  # noqa: E402
from mcp.server.extension import Extension, MethodBinding  # noqa: E402
from mcp.server.mcpserver import MCPServer, require_client_extension  # noqa: E402
from mcp.shared.exceptions import MCPError  # noqa: E402
from mcp_types import CallToolResult, Request, RequestParams, Result  # noqa: E402

from system_info.progress import watch_cpu  # noqa: E402

TASKS = "io.modelcontextprotocol/tasks"

# This dictionary stands in for a database. The key is the taskId, because no
# session and no connection could tell us which task a poll is about.
STORE: dict[str, dict[str, Any]] = {}
RUNNING: dict[str, asyncio.Task[None]] = {}


# --- wire shapes the core schema does not define ---------------------------


class TaskIdParams(RequestParams):
    task_id: str


class GetTaskRequest(Request[TaskIdParams, Literal["tasks/get"]]):
    method: Literal["tasks/get"] = "tasks/get"
    params: TaskIdParams

    # Over HTTP, the SDK copies this field of params into the Mcp-Name header.
    # A load balancer can then send the poll to the copy of the server that
    # holds the task, without reading the body.
    name_param = "taskId"


class CancelTaskRequest(Request[TaskIdParams, Literal["tasks/cancel"]]):
    method: Literal["tasks/cancel"] = "tasks/cancel"
    params: TaskIdParams
    name_param = "taskId"


class GetTaskResult(Result):
    # Only "complete" is accepted here. A tasks/get result that said "task" would
    # fail validation.
    result_type: Literal["complete"]
    task_id: str
    status: str
    created_at: str
    last_updated_at: str
    ttl_ms: int | None
    poll_interval_ms: int
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None


class AckResult(Result):
    """The empty acknowledgement that answers tasks/cancel."""

    result_type: Literal["complete"]


class CreateTaskResult(Result):
    result_type: Literal["task"]
    task_id: str
    status: str
    created_at: str
    last_updated_at: str
    ttl_ms: int | None
    poll_interval_ms: int


# --- server side -----------------------------------------------------------


def declared_tasks(ctx: Any) -> bool:
    """Did the client declare the extension on this very request?"""
    caps = ctx.session.client_capabilities
    return bool(caps and caps.extensions and TASKS in caps.extensions)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def lookup(task_id: str) -> dict[str, Any]:
    if task_id not in STORE:
        raise MCPError(code=-32602, message="Failed to retrieve task: Task not found")
    return STORE[task_id]


def public(task: dict[str, Any]) -> dict[str, Any]:
    """The fields of a task that are sent in every status, so without the result."""
    return {k: v for k, v in task.items() if k != "result"}


class TasksExtension(Extension):
    """Two new methods, and an interceptor that sees each tools/call first."""

    identifier = TASKS

    def methods(self) -> tuple[MethodBinding, ...]:
        async def get_task(ctx: Any, params: TaskIdParams) -> dict[str, Any]:
            # Check again. What the client declared on its tools/call does not
            # count here, because each request stands on its own.
            require_client_extension(ctx, TASKS)
            task = lookup(params.task_id)
            # The poll itself is finished, so its resultType is "complete". Only the
            # result that creates the task says "task".
            body = {"resultType": "complete", **public(task)}
            if task["status"] == "completed":
                body["result"] = task["result"]
            return body

        async def cancel_task(ctx: Any, params: TaskIdParams) -> dict[str, Any]:
            require_client_extension(ctx, TASKS)
            lookup(params.task_id)
            running = RUNNING.get(params.task_id)
            if running is not None and not running.done():
                running.cancel()  # our choice: the specification only asks for an answer
            return {"resultType": "complete"}

        return (
            MethodBinding(method="tasks/get", params_type=TaskIdParams, handler=get_task),
            MethodBinding(method="tasks/cancel", params_type=TaskIdParams, handler=cancel_task),
        )

    async def intercept_tool_call(self, params: Any, ctx: Any, call_next: Any) -> Any:
        if not declared_tasks(ctx):
            return await call_next(ctx)  # no declaration, so an ordinary call
        if params.name != "watch_cpu":
            return await call_next(ctx)  # only the slow tool becomes a task
        arguments = dict(params.arguments or {})
        if arguments.get("seconds", 5) < 2:
            return await call_next(ctx)  # our choice: short work is answered directly

        task_id = str(uuid.uuid4())  # random, so that nobody can guess it
        stamp = now()
        STORE[task_id] = {
            "taskId": task_id,
            "status": "working",
            "createdAt": stamp,
            "lastUpdatedAt": stamp,
            "ttlMs": 60000,
            "pollIntervalMs": 500,
        }
        RUNNING[task_id] = asyncio.create_task(run(task_id, arguments))
        return {"resultType": "task", **STORE[task_id]}


async def call_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    """The CallToolResult that an ordinary call would have returned.

    The original request has been answered, so there is nothing left to report
    progress on. We call the function without a ctx, and it reports none.
    """
    try:
        data = asdict(await watch_cpu(**arguments))
    except Exception:
        # In an ordinary call, the SDK turns a crash of the tool into a result
        # with isError true. A task has to report the same result.
        text = "Error executing tool watch_cpu"
        return {"content": [{"type": "text", "text": text}], "isError": True}
    return {
        "content": [{"type": "text", "text": json.dumps(data)}],
        "structuredContent": data,
        "isError": False,
    }


async def run(task_id: str, arguments: dict[str, Any]) -> None:
    """Do the work in the background, and record how it ended in every case."""
    task = STORE[task_id]
    try:
        task["result"] = await call_tool(arguments)
        task["status"] = "completed"  # also when the result has isError true
    except asyncio.CancelledError:
        task["status"] = "cancelled"
    except Exception:  # a fault outside the tool
        task["error"] = {"code": -32603, "message": "Internal error"}
        task["status"] = "failed"
    task["lastUpdatedAt"] = now()


server = MCPServer("tasks-demo", extensions=[TasksExtension()])
server.add_tool(watch_cpu, title="Watch CPU over time")


# --- client side -----------------------------------------------------------


async def resolve(created: CreateTaskResult, ctx: ClaimContext) -> CallToolResult:
    """Poll the task to its end, and return the result that the caller asked for."""
    seen: list[str] = []
    while True:
        got = await ctx.session.send_request(
            GetTaskRequest(params=TaskIdParams(task_id=created.task_id)), GetTaskResult
        )
        if not seen or seen[-1] != got.status:
            seen.append(got.status)
        if got.status == "completed":
            print("  statuses seen while polling:", " -> ".join(seen))
            return CallToolResult.model_validate(got.result)
        if got.status in ("failed", "cancelled"):
            raise RuntimeError(f"task {created.task_id} ended {got.status}")
        await asyncio.sleep(got.poll_interval_ms / 1000)


class TasksClientExtension(ClientExtension):
    identifier = TASKS

    def claims(self) -> tuple[ResultClaim[CreateTaskResult], ...]:
        return (ResultClaim(result_type="task", model=CreateTaskResult, resolve=resolve),)


# --- the demonstration -----------------------------------------------------


def summary(result: CallToolResult) -> str:
    data = result.structured_content or {}
    return f"resultType {result.result_type}, {len(data.get('samples', []))} samples"


async def main() -> None:
    async with Client(server, extensions=[TasksClientExtension()]) as tasks_client:
        print("server advertises:", tasks_client.server_capabilities.extensions)
        print("tasks client, watch_cpu seconds=1:")
        result = await tasks_client.call_tool("watch_cpu", {"seconds": 1})
        print("  got", summary(result), "(answered directly)")
        print("tasks client, watch_cpu seconds=3:")
        result = await tasks_client.call_tool("watch_cpu", {"seconds": 3})
        print("  got", summary(result))

    # The same server and the same tool. This client does not declare the
    # extension, so the interceptor lets its call through.
    async with Client(server) as plain_client:
        print("plain client, watch_cpu seconds=3:")
        result = await plain_client.call_tool("watch_cpu", {"seconds": 3})
        print("  got", summary(result), "(no task involved)")


if __name__ == "__main__":
    asyncio.run(main())
