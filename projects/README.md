# Projects

- **mcp-p01 [house-call](house-call/README.md)** (a program for the command line), built after post 23: it visits an MCP server as a host would, and says what is broken and what will confuse a model or a person. Version 0.1.0 (2026-12-26), under the git tag `house-call-v0.1.0`; nothing is published to PyPI. It is evaluated with 36 planted faults and 50 interrupted visits (`house-call/docs/EVALUATION.md`).

The four builds the posts call "Project 1" to "Project 4" are taught inside the posts, and their code is in each post's code panel:

| Build | Posts |
|---|---|
| Project 1: A secure database analyst | [post 13](mcp-013), [post 14](mcp-014) |
| Project 2: A DevOps first responder | [post 15](mcp-015), [post 16](mcp-016) |
| Project 3: A deep research browser | [post 17](mcp-017), [post 18](mcp-018) |
| Project 4: One server, every client | [post 23](mcp-023) |

Each is a self-contained `uv` project with an in-memory test suite. A build that is later released as a packaged service gets its own directory here, with its own README and release notes.
