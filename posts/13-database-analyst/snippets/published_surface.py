"""Post 13, Section 9: what the analyst server publishes, and what JSON makes of a row.

The first part prints what a client learns about the server. For each tool you see
the names of its inputs, its output schema, and its annotations, and then come the
addresses of the resources. Look at `query_database`: it takes `sql` and nothing else,
and its `readOnlyHint` is true. That is a hint, and nothing in this list enforces it.

The second part passes one value of each awkward type through the project's
`jsonable()`. Look at the first line: an exact decimal number becomes a string, because
a float could lose cents.

The client is connected in memory, and DATABASE_URL is empty, so no database is needed.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no cache files behind in the project
ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "posts" / "13-database-analyst" / "snippets" / "project" / "postgres-analyst"

import asyncio  # noqa: E402
import datetime as dt  # noqa: E402
import decimal  # noqa: E402
import ipaddress  # noqa: E402
import uuid  # noqa: E402

# Empty values mean "not set" to the project, so it opens no connection to a database.
os.environ.update(DATABASE_URL="", DATABASE_WRITE_URL="", ENABLE_WRITES="false")
sys.path.insert(0, str(PROJECT / "src"))

from mcp import Client  # noqa: E402

from pg_analyst import mcp  # noqa: E402
from pg_analyst.query import jsonable  # noqa: E402


async def main() -> None:
    async with Client(mcp) as client:
        for tool in (await client.list_tools()).tools:
            out = tool.output_schema or {}
            hints = tool.annotations.model_dump(by_alias=True, exclude_none=True)
            hints.pop("title", None)  # a display name, and not a hint
            print(f"tool {tool.name}")
            print(f"  input properties : {list(tool.input_schema['properties'])}")
            print(f"  output schema    : {out.get('title')}, required {out.get('required')}")
            print("  annotations      : " + " ".join(f"{k}={v}" for k, v in hints.items()))
        resources = sorted(str(r.uri) for r in (await client.list_resources()).resources)
        templates = [t.uri_template for t in (await client.list_resource_templates()).resource_templates]
        print(f"resources: {resources}")
        print(f"templates: {templates}")

    print("\njsonable(), one value of each type a row can carry:")
    for value in (
        decimal.Decimal("639.98"),
        dt.datetime(2026, 7, 24, 9, 30, tzinfo=dt.timezone.utc),
        dt.date(2026, 7, 24),
        dt.timedelta(days=2, hours=3),
        uuid.UUID("12345678-1234-5678-1234-567812345678"),
        ipaddress.ip_address("192.0.2.10"),
        b"\x89PNG\r\n\x1a\n" + bytes(8),
    ):
        print(f"  {type(value).__name__:<12} -> {jsonable(value)!r}")


asyncio.run(main())
