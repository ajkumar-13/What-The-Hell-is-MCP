# What The Hell is MCP?

A free, beginner-first series of 24 posts on the **Model Context Protocol (MCP)**, the open standard that lets AI applications talk to tools and data, taught from zero against protocol revision **2026-07-28** and nothing else. It starts with the $N \times M$ integration argument, reads the wire format and both transports field by field before any SDK call, and then builds a server, a client, and a permission-gated host in Python. Seven posts build four real projects: a PostgreSQL analyst, a Kubernetes first responder, a research browser, and a knowledge base served to six hosts. Four more cover security, authorisation, deployment, and publishing. A reader who finishes it can design, build, test, secure, deploy, and publish an MCP server that real hosts connect to, write a client and a host from a blank file, and read the specification itself without a guide.

Every code sample is Python. The protocol itself is language-neutral, and the wire formats shown here are exactly what a TypeScript, Go, or Rust server would send; only the SDK calls would differ.

## What a reader builds

- A system-information server, grown across Part II from one tool to tools with structured output, resources, a prompt, completions, an elicitation-gated tool, and long-running work.
- A client that connects over stdio, Streamable HTTP, or in memory through one code path, and a host that merges many servers into one catalogue behind a permission gate.
- An in-memory test suite for each of them, with a real client on the other end and no subprocess, socket, or host.
- Four projects: a read-only PostgreSQL analyst that then gains audited, human-approved writes; a Kubernetes first responder that diagnoses and then remediates with approval and blast-radius limits; a research browser that measures what it discards and calls a model of its own; and one knowledge-base server configured for six hosts and a plain Python client.
- The production layer: an OAuth 2.1 resource server, a container behind a round-robin load balancer with tracing, and a `server.json` ready for the registry.

## The posts

### Part I - Foundations

After this part a reader can state the $N \times M$ argument, assign any responsibility to the host, the client, or the server, write a valid MCP request by hand with nothing but an HTTP client, and choose a transport from the shape of a deployment.

1. [01 - What MCP is, and the problem it solves](mcp-001)
2. [02 - The architecture: hosts, clients, and servers](mcp-002)
3. [03 - The wire protocol: JSON-RPC, discovery, and the stateless model](mcp-003)
4. [04 - Transports: stdio and Streamable HTTP](mcp-004)

### Part II - Building servers

After this part a reader has a running server with tools, a templated resource, a prompt, a completion handler, an elicitation-gated tool, and a long-running task, and can say which primitive a given piece of data belongs behind.

5. [05 - Your first MCP server](mcp-005)
6. [06 - Tools in depth: schemas, structured output, and annotations](mcp-006)
7. [07 - Resources and prompts: the primitives that are not tools](mcp-007)
8. [08 - Elicitation and MRTR: asking the user mid-call](mcp-008)
9. [09 - Tasks: work that outlives a single request](mcp-009)

### Part III - Clients, hosts, and testing

After this part a reader has written a client and a permission-gated multi-server host and can test any server in memory with no subprocess and no human.

10. [10 - Building your own MCP client](mcp-010)
11. [11 - Building a host: the tool loop, many servers, and permissions](mcp-011)
12. [12 - Testing and debugging MCP](mcp-012)

### Part IV - Projects

After this part a reader has built three projects whose refusals, approvals, and byte counts are checked by committed tests, and can put a human on the critical path of a mutation in a parameter the model cannot forge.

13. [13 - Project 1: A secure database analyst](mcp-013)
14. [14 - Project 1: Writes, transactions, and an audit trail](mcp-014)
15. [15 - Project 2: A DevOps first responder](mcp-015)
16. [16 - Project 2: Safe remediation with approval](mcp-016)
17. [17 - Project 3: A deep research browser](mcp-017)
18. [18 - Project 3: Server-side model calls and multi-page research](mcp-018)

### Part V - Production

After this part a reader can name every attack class by where it crosses the trust boundary, validate a token for an audience that is the server itself, containerise a server behind a round-robin load balancer, and publish it to the registry.

19. [19 - Security: the attacks the protocol does not stop](mcp-019)
20. [20 - Authorization: OAuth 2.1 for MCP servers](mcp-020)
21. [21 - Deploying to production: containers, scaling, and observability](mcp-021)
22. [22 - Publishing: the registry, server.json, and MCPB bundles](mcp-022)

### Part VI - Interoperability and the frontier

After this part a reader can configure the same server in six hosts, declare and degrade any extension, ship a tool that returns an interface, and take a change through the Specification Enhancement Proposal process.

23. [23 - Project 4: One server, every client](mcp-023)
24. [24 - MCP Apps, extensions, and where the protocol goes next](mcp-024)

## Where to start

A reader who has never built an MCP server starts at Post 01, which gets a published server running in a host the reader already uses, before any theory. From there the reader can take Part I in order, or go straight to Post 05, write a server, and come back for the wire format later.

A reader who already builds servers against an older revision and wants only what changed in 2026-07-28 reads three posts: [Post 03](mcp-003) for the stateless model, [Post 08](mcp-008) for what replaced the server-to-client channel, and [Post 09](mcp-009) for long-running work and the extension model.

A reader about to ship a server to other people reads [Post 19](mcp-019) first. It is the post most likely to change what gets built.

## Before starting

The series assumes comfort reading Python (functions, classes, `async` and `await`) and a willingness to run commands in a terminal. It assumes no protocol, networking, OAuth, or AI-engineering background: JSON-RPC 2.0, OAuth 2.1, and the transport layer are each built up from scratch where they are needed, and every acronym is expanded on first use in every post. It depends on no other series. The tools are Python 3.12 or newer, [uv](https://docs.astral.sh/uv/), and a terminal; the projects of Part IV also talk to PostgreSQL, a local Kubernetes cluster, and a headless browser in their "Running it" sections, but their test suites need none of them.

## How a post is organised

Each post opens with a short summary and a scene from everyday life, then works through numbered sections from the question to the code. A one-minute version, the prerequisites, and what the reader will be able to do afterwards stand at the top. Problems and tips stand at the step where they matter, and questions along the way let the reader predict a result or find a mistake. Each post closes with a case to decide, a recap of the common pitfalls, further reading, and what to read next. Each part ends with a mystery case, a page of its own: something strange has happened, there are a few suspects, and eight or nine questions lead to the cause with the ideas of the part. The order inside a post is always picture, then intuition, then wire format, then code: the JSON that crosses the wire is shown before the SDK call that produces it, so a reader can debug with `curl` and a text editor rather than trusting a library. Every post has hand-made figures that read correctly in light and dark mode, in a colour-blind-safe palette shared across the series: client side blue, server side terracotta, and a request always flowing from blue to terracotta. The series website shows each post's questions, with hints and worked explanations, beside the post.

## The protocol revision and the SDK

- **Protocol revision:** 2026-07-28, throughout. Removed mechanisms (`initialize`, sessions, the server-to-client request channel) appear only as things a reader will meet in older code.
- **Python SDK:** `mcp==2.3.0`, pinned exactly in every project and in the root environment.

**A note on timing.** This edition was written against protocol revision 2026-07-28 and the stable Python SDK `mcp==2.3.0`. Every code sample was executed, not transcribed from documentation, and each project pins the exact SDK release it was tested against. A reader arriving later should expect newer 2.x releases to exist and a few of the smaller details here to have moved; the posts say which behaviours are the SDK's rather than the specification's.

## What is measured

- Every transcript in a post was produced against `mcp==2.3.0`, and every claim about the protocol cites the specification page that supports it.
- Every project ships a test suite that runs in memory, with no outside network, database, cluster, or browser: the first server passes 29 tests, the client and host 180, the database analyst 216 (with 13 more that run only against a live PostgreSQL), the DevOps responder 132, the research browser 208 (with one more that needs the optional model-provider extra), the authorisation server 27, the knowledge base 67, and the Apps server 13.
- Where a post quotes a number, it names the script or the test suite that produces it. Wall-clock durations vary by machine and are given as examples, not as results.

## The code

There is no library to install. One project, house-call, is released separately. Every script a post names opens in that post's code panel: press Run and it prints the transcript the post quotes. Each project is a self-contained `uv` project in the post that starts it, and the posts that extend it show the same project in their own code panel, so the code at the end of a part is the code the posts describe.

| Project | What it is | Posts |
|---|---|---|
| First server | the system-information server | [05](mcp-005) to [09](mcp-009), [12](mcp-012), [21](mcp-021), [22](mcp-022) |
| Client and host | the client and the multi-server host | [10](mcp-010) to [12](mcp-012) |
| Database analyst | Project 1 | [13](mcp-013), [14](mcp-014) |
| DevOps responder | Project 2 | [15](mcp-015), [16](mcp-016) |
| Research browser | Project 3 | [17](mcp-017), [18](mcp-018) |
| Authorisation | the OAuth 2.1 resource server and a toy authorisation server | [20](mcp-020) |
| Deployment | container configuration for the first server, with no second copy of it | [21](mcp-021) |
| Knowledge base | Project 4, one server for every host | [23](mcp-023) |
| Apps | a tool that returns an MCP Apps interface | [24](mcp-024) |

Everything runs on a laptop. A stdio server writes nothing to standard output except protocol messages; every project logs to standard error.

## The project

[house-call](mcp-p01), after post 23, is a command-line program that visits an MCP server as a host would, and says what is broken and what will confuse a model. Its page tells how it was built, what was promised before the test and what was measured, and has a download. It needs no model and no API key.

## The poster

[The poster](poster/one-page-of-mcp.svg) puts the whole protocol on one canvas, in eight panels: the three roles, the three primitives and who triggers each, the shape of a self-describing request, the methods, including what this revision removed, the MRTR loop, the split between protocol errors and tool execution errors, the two transports, and a security checklist.
