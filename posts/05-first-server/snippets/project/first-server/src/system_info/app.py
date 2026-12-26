"""The server instance itself.

Everything else in this package imports `mcp` from here and hangs a tool, a
resource, or a prompt off it. Keeping the instance in its own module is what
lets the registrations live in separate files without a circular import.
"""

from __future__ import annotations

import logging
import sys

from mcp.server.mcpserver import MCPServer

from .request_state import request_state_security

# Under the stdio transport, standard output carries the protocol, and nothing
# else may be written there. So every log line goes to standard error, which a
# host may keep in a log file. Set this up before any other module has a chance
# to write something.
logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)

log = logging.getLogger("system-info")

# The SDK does not look the version up: without the argument it sends an empty string.
# A test compares it with pyproject.toml.
mcp = MCPServer("system-info", version="0.2.0", request_state_security=request_state_security())
