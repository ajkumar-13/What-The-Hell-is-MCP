"""Post 09, Sections 1, 10 and 12: what the Python SDK ships for tasks.

The script starts nothing. It imports the installed packages mcp and mcp-types
and lets them speak for themselves: the parameters of the tool decorator, the
task types and the revision that their own docstrings name, and the parts on
which an extension can be built.

Look at two things. The per-tool field `taskSupport` is counted once in the
models of 2025-11-25 and not at all in those of 2026-07-28. And every task type
that exists is marked "2025-11-25 only".
"""

from __future__ import annotations

import importlib
import inspect
from importlib.metadata import version

import mcp_types
from mcp.client.extension import advertise
from mcp.server.extension import MethodBinding
from mcp.server.mcpserver import MCPServer
from mcp_types.jsonrpc import MISSING_REQUIRED_CLIENT_CAPABILITY


def first_line(obj: object) -> str:
    return inspect.getdoc(obj).splitlines()[0]


print(f"mcp {version('mcp')}, mcp-types {version('mcp-types')}")

# The SDK generates one module of wire models per revision from that
# revision's schema; count the per-tool task field in each.
for revision in ("2025_11_25", "2026_07_28"):
    module = importlib.import_module(f"mcp_types._v{revision}")
    print(f"'taskSupport' in the {revision.replace('_', '-')} wire models:",
          inspect.getsource(module).count("taskSupport"))
print("MCPServer.tool parameters:", list(inspect.signature(MCPServer.tool).parameters))

print("\nTask types in mcp_types:")
for name in ("Task", "CreateTaskResult", "ToolExecution", "GetTaskRequest",
             "CancelTaskRequest", "GetTaskPayloadRequest", "ListTasksRequest",
             "UpdateTaskRequest"):
    cls = getattr(mcp_types, name, None)
    print(f"  {name:22} {first_line(cls) if cls else 'absent'}")
print("Task fields:", list(mcp_types.Task.model_fields))
print("CreateTaskResult fields:", list(mcp_types.CreateTaskResult.model_fields))
print("ClientCapabilities fields:", list(mcp_types.ClientCapabilities.model_fields))

print("\nMISSING_REQUIRED_CLIENT_CAPABILITY =", MISSING_REQUIRED_CLIENT_CAPABILITY)
print("mcp.server.extension:", first_line(inspect.getmodule(MethodBinding)))
print("MethodBinding:", first_line(MethodBinding))
name_param = inspect.getsource(mcp_types.Request).split("name_param", 1)[1]
print("Request.name_param:", name_param.split('"""')[1].strip().splitlines()[0])
print("advertise:", " ".join(inspect.getdoc(advertise).split("\n\n")[1].split()))
