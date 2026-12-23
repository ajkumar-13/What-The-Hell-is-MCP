"""Send twelve requests to a real server, ten of them broken, and print what comes back.

Each request is built exactly as raw_discover.py builds it, and then changed in
one way. So when an answer differs from the good one at the end, that one change
is the reason. Number 2 is a surprise: it looks broken and is not.

For each request the script prints the HTTP status, and then either the JSON-RPC
error or the start of the result. Look for the failures that arrive with status
200: these are the ones that a careless client takes for a success.

The script starts the server of post 05 on this machine and stops it again.
"""

from __future__ import annotations

import json
import sys

import httpx

sys.dont_write_bytecode = True  # so that the import below leaves no cache folder behind
from raw_discover import PROTOCOL_VERSION, build, headers, local_server, read_result


def show(label: str, response: httpx.Response) -> None:
    """Print the status, and then the error or the start of the result."""
    message = read_result(response)
    print(label)
    if "error" in message:
        error = message["error"]
        line = f"  HTTP {response.status_code}  error {error['code']}  {error['message']}"
        if "data" in error:
            line += f"  data={json.dumps(error['data'], separators=(',', ':'))}"
        print(line + f"  id={json.dumps(message.get('id'))}")
    else:
        result = message["result"]
        if "tools" in result:
            # A tools/list that succeeded. It has tools and no text to quote.
            print(f"  HTTP {response.status_code}  result  {len(result['tools'])} tools")
            return
        content = result.get("content") or [{}]
        lines = content[0].get("text", "").splitlines() or ["(no text)"]
        print(f"  HTTP {response.status_code}  result  isError={json.dumps(result.get('isError', False))}  {lines[0]}")


def main() -> None:
    with local_server() as url, httpx.Client(timeout=30.0) as client:

        def send(label, body, hdrs):
            show(label, client.post(url, content=json.dumps(body), headers=hdrs))

        # 1. The specification's feature pages leave out _meta for brevity. We send such a request as printed.
        body = build(1, "tools/list")
        del body["params"]["_meta"]
        send("_meta left out, as the feature pages print requests", body, headers("tools/list"))

        # 2. clientInfo is a SHOULD in the specification, so a server has to do without it.
        body = build(2, "tools/list")
        del body["params"]["_meta"]["io.modelcontextprotocol/clientInfo"]
        send("clientInfo left out", body, headers("tools/list"))

        # 3. A revision that the server does not implement. Body and header agree, so only the revision is wrong.
        body = build(3, "tools/list")
        body["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"] = "1900-01-01"
        hdrs = headers("tools/list")
        hdrs["MCP-Protocol-Version"] = "1900-01-01"
        send("unsupported revision 1900-01-01", body, hdrs)

        # 4. The header names another method than the body.
        hdrs = headers("tools/list")
        hdrs["Mcp-Method"] = "prompts/list"
        send("Mcp-Method header disagrees with the body", build(4, "tools/list"), hdrs)

        # 5. A tools/call without the Mcp-Name header, which has to repeat the name of the tool.
        body = build(5, "tools/call", {"name": "get_system_info", "arguments": {}})
        send("Mcp-Name left out of a tools/call", body, headers("tools/call"))

        # 6. A typing error in the method.
        send("unknown method", build(6, "tools/lsit"), headers("tools/lsit"))

        # 7. A typing error in the name of the tool. Compare its answer with number 6.
        body = build(7, "tools/call", {"name": "get_wether", "arguments": {}})
        send("unknown tool name", body, headers("tools/call", "get_wether"))

        # 8. A well-formed tools/call. The tool wants a string here, and gets a number.
        body = build(8, "tools/call", {"name": "find_process", "arguments": {"name": 42}})
        send("argument of the wrong type", body, headers("tools/call", "find_process"))

        # 9. Here the request itself has the wrong shape, because arguments has to be an object.
        body = build(9, "tools/call", {"name": "find_process", "arguments": "python"})
        send("arguments that are not an object", body, headers("tools/call", "find_process"))

        # 10. This tool has to ask the user, and our request declares no way to do that.
        #     The process id does not matter, because the server refuses before the tool runs.
        body = build(10, "tools/call", {"name": "terminate_process", "arguments": {"pid": 999999}})
        send("elicitation needed but not declared", body, headers("tools/call", "terminate_process"))

        # 11. The message breaks off in the middle, so it is not JSON.
        response = client.post(url, content=b'{"jsonrpc": "2.0", "id": 11,', headers=headers("tools/list"))
        show("unparseable JSON", response)

        # 12. A request with nothing missing, for comparison.
        response = client.post(url, content=json.dumps(build(12, "tools/list")), headers=headers("tools/list"))
        tools = read_result(response)["result"]["tools"]
        print("nothing missing")
        print(f"  HTTP {response.status_code}  result  {len(tools)} tools at revision {PROTOCOL_VERSION}")


if __name__ == "__main__":
    main()
