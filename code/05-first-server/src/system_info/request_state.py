"""The key that seals `requestState`, shared between replicas through a file.

`terminate_process` confirms through MRTR, and the SDK seals the state of that
round trip with a key it generates inside each process unless a policy is
passed. Post 21 runs replicas behind a round robin, where a retry can reach a
process that did not mint the state, so every replica reads one key file.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from mcp.server.mcpserver import RequestStateSecurity

KEY_FILE_VARIABLE = "SYSTEM_INFO_REQUEST_STATE_KEY_FILE"


def request_state_security(environ: Mapping[str, str] = os.environ) -> RequestStateSecurity | None:
    """The key that seals `requestState`, shared through a file when one is named.

    `terminate_process` confirms through MRTR, and the SDK seals the state of
    that round trip. With no policy the key is generated inside each process,
    so a retry that a load balancer sends to another replica cannot be opened
    there. Every replica pointed at the same key file (post 21 mounts it as a
    compose secret) opens what any other sealed. Unset, nothing changes.
    """
    path = environ.get(KEY_FILE_VARIABLE)
    if not path:
        return None
    try:
        key = Path(path).read_bytes().rstrip(b"\r\n")
    except OSError as exc:
        raise RuntimeError(f"{KEY_FILE_VARIABLE} names {path!r}, which cannot be read: {exc}") from exc
    if not key:
        raise RuntimeError(f"{KEY_FILE_VARIABLE} names {path!r}, which is empty; it must hold the shared key")
    return RequestStateSecurity(keys=[key])
