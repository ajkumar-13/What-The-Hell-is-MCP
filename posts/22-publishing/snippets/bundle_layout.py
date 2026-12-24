"""Post 22, Section 7: the layout of an MCPB bundle, and the hash that the registry asks for.

The script packs the minimal manifest from the MCPB repository and a
placeholder for the program into a ZIP file in memory, and prints its
`fileSha256`. Then it appends a block where `mcpb sign` in v2.1.2 puts the
signature: a marker, a length of four bytes, the signature, and a closing marker. The
signature is only a row of placeholder bytes, so nothing is really signed.

Compare the two parts of the output: which bytes stay the same, what Python
still finds in the ZIP file, and what happens to the hash. Python is a lenient
reader here. A host may be stricter.

The timestamps in the ZIP file are fixed, so every run prints the same hashes.
The `mcpb` tool itself is not used.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import struct
import zipfile

# The minimal manifest from MANIFEST.md in the MCPB repository, word for word.
MANIFEST = {
    "manifest_version": "0.3",
    "name": "my-extension",
    "version": "1.0.0",
    "description": "A simple MCP extension",
    "author": {"name": "Extension Author"},
    "server": {
        "type": "node",
        "entry_point": "server/index.js",
        "mcp_config": {
            "command": "node",
            "args": ["${__dirname}/server/index.js"],
            "env": {"API_KEY": "${user_config.api_key}"},
        },
    },
    "user_config": {
        "api_key": {
            "type": "string",
            "title": "API Key",
            "description": "Your API key for authentication",
            "sensitive": True,
            "required": True,
        }
    },
}

TOP_LEVEL_REQUIRED = ["name", "version", "description", "author", "server"]
SERVER_REQUIRED = ["type", "entry_point", "mcp_config"]
SERVER_TYPES = ["python", "node", "binary", "uv"]


def pack(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, data in files.items():
            archive.writestr(zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)), data)
    return buffer.getvalue()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    print("== manifest.json ==")
    missing = [key for key in TOP_LEVEL_REQUIRED if key not in MANIFEST]
    print(f"required top-level fields present: {not missing} {TOP_LEVEL_REQUIRED}")
    server = MANIFEST["server"]
    print(f"server fields present: {all(k in server for k in SERVER_REQUIRED)} {SERVER_REQUIRED}")
    print(f"server.type {server['type']!r} is one of {SERVER_TYPES}: {server['type'] in SERVER_TYPES}")
    print(f"mcp_config.command: {server['mcp_config']['command']!r}")

    bundle = pack({
        "manifest.json": json.dumps(MANIFEST, indent=2).encode(),
        "server/index.js": b"// placeholder entry point\n",
    })
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        print(f"\n== my-extension.mcpb, unsigned: {len(bundle)} bytes ==")
        print(f"members: {archive.namelist()}")
    unsigned_hash = sha256(bundle)
    print(f"fileSha256: {unsigned_hash}")
    print(f"matches ^[a-f0-9]{{64}}$: {re.fullmatch(r'[a-f0-9]{64}', unsigned_hash) is not None}")

    placeholder = b"\x30" + b"\x00" * 63  # stands in for the DER signature
    signed = bundle + b"MCPB_SIG_V1" + struct.pack("<I", len(placeholder)) + placeholder + b"MCPB_SIG_END"
    print(f"\n== the same file with a signature block appended: {len(signed)} bytes ==")
    print(f"first {len(bundle)} bytes unchanged: {signed[:len(bundle)] == bundle}")
    with zipfile.ZipFile(io.BytesIO(signed)) as archive:
        print(f"Python's zipfile still lists: {archive.namelist()}")
    signed_hash = sha256(signed)
    print(f"fileSha256: {signed_hash}")
    print(f"same hash as the unsigned file: {signed_hash == unsigned_hash}")

    print("\n== the registry's rule for an mcpb identifier: the URL contains 'mcp' ==")
    for url in (
        "https://github.com/username/image-processor-mcp/releases/download/v1.0.0/image-processor.mcpb",
        "https://github.com/username/images/releases/download/v1.0.0/images.zip",
    ):
        print(f"{'mcp' in url}: {url}")


main()
