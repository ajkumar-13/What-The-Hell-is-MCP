# 24 - MCP Apps, extensions, and where the protocol goes next

> **TL;DR.** The core of the Model Context Protocol (MCP) is deliberately finished, so everything new now arrives as an **extension**: a reverse Domain Name System (DNS) identifier, an entry in the capabilities that the client repeats on every request, off until both sides opt in, and a documented fallback when the other side says no. MCP Apps (`io.modelcontextprotocol/ui`) is the first official extension, and it lets a tool point at an interface that the host renders in a double-sandboxed frame while the same result still answers in text. This post builds the smallest working example against `mcp==2.3.0`, says plainly which parts of the Apps specification predate the stateless revision, names what the protocol still leaves open, and closes the series.
>
> **Prerequisites:** [Post 23](../23-multi-client/index.md), [Post 09](../09-tasks/index.md).
> **Safe to skip?** Skip it if the reader can already declare an extension in per-request capabilities and degrade without it, ship a `ui://` resource whose tool answers completely in text, tell the view-to-host `postMessage` channel apart from MCP's own, and say what an Extensions Track proposal needs before anyone will review it.
>
> **After reading, you will be able to:**
>
> - Declare, detect, and gracefully degrade any MCP extension, not just MCP Apps.
> - Ship a tool that returns a rendered interface with a text answer that stands on its own.
> - Read the postMessage dialect that a view and a host speak, and tell it apart from MCP itself.
> - Take a change through the Specification Enhancement Proposal process, from proposal to adoption.

![A tools/call result flowing two ways. Downward into the model as a text content block. Sideways into a host-rendered frame, fed by structuredContent and by a web document the host fetched earlier from a ui:// resource. The tool definition at the top carries a _meta.ui.resourceUri field that links the two paths.](diagrams/01-a-tool-result-that-renders.svg)

*One result, two audiences. The model reads `content`; the view reads `structuredContent`.*

---

## 1. The question: if the core is finished, how does anything new arrive?

The 2026-07-28 changelog is striking for how much of it is subtraction. No `initialize`. No sessions. No `ping`, no `logging/setLevel`, no server-to-client request channel, no Server-Sent Events (SSE) resumability. Tasks, which had been an experimental core feature, was moved *out* of core.

That is not a protocol running out of ideas. It is a protocol deciding what it is. The core now covers three server primitives, two transports, one discovery method, and a small set of patterns, and the bet behind the revision is that this is close to the right surface for something every host and every server must implement.

Everything else goes in an **extension**. [Post 09](../09-tasks/index.md) met the mechanism from the inside, through tasks. This post looks at it as the growth model for the whole ecosystem, because that is what it now is.

### What an extension is

Specification Enhancement Proposal (SEP) 2133 created the mechanism and defines it:

> An MCP extension is an optional addition to the specification that defines capabilities beyond the core protocol. Extensions enable functionality that may be modular (e.g., distinct features like authentication), specialized (e.g., industry-specific logic), or experimental (e.g., features being incubated for potential core inclusion).

Four rules govern all of them.

**They are identified by reverse DNS notation.** The format is `{vendor-prefix}/{extension-name}`, following the same grammar as `_meta` keys except that the prefix is mandatory. Any prefix whose *second label* is `modelcontextprotocol` or `mcp` is reserved: `io.modelcontextprotocol/`, `dev.mcp/`, and `com.mcp.tools/` are all off limits, while `com.example.mcp/` is fine because its second label is `example`. A breaking change must take a new identifier, such as `io.modelcontextprotocol/oauth-client-credentials-v2`; a compatible change is better expressed as a flag or a version inside the settings object.

**They are declared in an `extensions` map on capabilities**, from identifier to a settings object, where `{}` means "supported, no settings". Since there is no handshake in this revision, the client's declaration rides in `_meta` on **every request**, and the server's appears in the `server/discover` result. [snippets/wire_meta.py](snippets/wire_meta.py) connects the client of the Python software development kit (SDK), declaring MCP Apps, to this post's server in memory and keeps every frame the client writes. The `_meta` of its `tools/call`:

```json
{
  "io.modelcontextprotocol/protocolVersion": "2026-07-28",
  "io.modelcontextprotocol/clientInfo": {
    "name": "mcp",
    "version": "0.1.0"
  },
  "io.modelcontextprotocol/clientCapabilities": {
    "extensions": {
      "io.modelcontextprotocol/ui": {
        "mimeTypes": [
          "text/html;profile=mcp-app"
        ]
      }
    }
  }
}
```

The same script reports `every request declared io.modelcontextprotocol/ui: True (3 of 3)`, for `server/discover`, `tools/list` and `tools/call` alike. The server's half, as the `server/discover` result carries it:

```json
{
  "prompts": {
    "listChanged": true
  },
  "resources": {
    "subscribe": true,
    "listChanged": true
  },
  "tools": {
    "listChanged": true
  },
  "extensions": {
    "io.modelcontextprotocol/ui": {}
  }
}
```

**They are disabled by default and require explicit opt-in.** Not "on unless configured off". Off unless a developer turned them on, on both sides.

**They must degrade gracefully.** SEP-2133 is normative about it:

> If one party supports an extension but the other does not, the supporting party MUST either revert to core protocol behavior or reject the request with an appropriate error if the extension is mandatory.

There is a security default in the same document worth carrying into every extension: both sides **should** treat any field an extension introduces as untrusted and validate it comprehensively. An extension is not a trusted channel.

### A warning about the official pages

When this series read them on 2026-07-26, `/extensions/overview`, SEP-2133 itself, and the client support matrix all still documented extension negotiation as something that happens inside an `initialize` handshake, with a `2025-06-18` protocol revision in the examples. Those pages had not been updated for the stateless revision. The authoritative text is the extension-negotiation section of the specification's *Versioning and compatibility* page, which shows bare `capabilities` objects with no `initialize` wrapper, and the SDK follows it, as the frames above show. This is not the last place in this post where an extension document is a revision behind.

## 2. MCP Apps: a tool that returns an interface

`io.modelcontextprotocol/ui` is the first official MCP extension. Its launch announcement of January 2026 calls it exactly that and "ready for production", and unlike tasks its status is unambiguous: the specification file in the `ext-apps` repository lives at `specification/2026-01-26/apps.mdx`, and its header reads `Status: Stable (2026-01-26)`.

The idea is small. A tool that returns a list of flights returns text, and the host prints the text. With MCP Apps the same tool also points at a user interface (UI) document that the host can render inline, fed by the same result. The extension reserves two things: the `ui://` scheme, and the `io.modelcontextprotocol/ui` label.

### The linkage: one field on the tool

[snippets/apps_surface.py](snippets/apps_surface.py) lists the tools of this post's server. The `world_clock` entry carries the keys `['name', 'title', 'description', 'inputSchema', 'outputSchema', 'annotations', '_meta']`, and the script prints the three that matter here:

```json
{
  "name": "world_clock",
  "title": "World clock",
  "_meta": {
    "ui": {
      "resourceUri": "ui://world-clock/app.html"
    }
  }
}
```

That is the whole of it on the tool side. `_meta.ui.resourceUri` names a resource, and the host knows to fetch and render it.

There is a second field, `_meta.ui.visibility`, an array defaulting to `["model", "app"]`. Drop `"model"` and the host **must not** put the tool in the model's tool list, which is how a `refresh_dashboard` tool that only the interface can call is written. Drop `"app"` and the host **must** reject a call to it from a view. The `"app"` scope is per server; a view calling into a *different* server is always blocked. Both rules bind the host: the server publishes the field and keeps listing the tool, as section 10 shows.

One deprecation to recognize in older code: the flat `_meta["ui/resourceUri"]` form is deprecated in favor of the nested `_meta.ui.resourceUri` above.

### The `ui://` resource

The document itself is an ordinary MCP resource with two constraints. Its Uniform Resource Identifier (URI) **must** use the `ui://` scheme, and its Multipurpose Internet Mail Extensions (MIME) type **must** be `text/html;profile=mcp-app`. Content arrives in `text` or base64 `blob`, and it must be a valid HyperText Markup Language (HTML) 5 document. The same script reads the widget back, cutting the document to its first 40 characters:

```json
{
  "uri": "ui://world-clock/app.html",
  "mimeType": "text/html;profile=mcp-app",
  "_meta": {
    "ui": {
      "csp": {
        "connectDomains": [],
        "resourceDomains": []
      },
      "prefersBorder": true
    }
  },
  "text": "<!DOCTYPE html>\n<html lang=\"en\">\n  <head..."
}
```

The whole document is 7,355 characters. The host **must** fetch it with `resources/read`, and **may** prefetch and cache it. Because UI documents are discovered through tool metadata rather than through browsing, a server **may** omit them from `resources/list` entirely; the SDK does not, and this server's `resources/list` returns the widget as its one resource.

Predeclaring the document rather than embedding it in each result buys four things the specification names: performance, because the host can preload before the tool ever runs; security, because the host can review templates at connection time; caching, because the static template is separated from the dynamic data; and auditability, because every UI document on a server is enumerable. An inline document gets none of the four.

### Two audiences, one result

This is the design point that decides whether an app is good.

| Field | Audience | Rule |
|---|---|---|
| `content` | the model, and every text-only host | **Must** be meaningful even when a UI exists |
| `structuredContent` | the view | Not added to the model's context |
| `_meta` | neither | Timestamps and versions, not intended for the model's context |

A tool whose `content` says "see the widget" has broken graceful degradation, and it has also made itself useless to the model that called it. The specification requires a meaningful `content` array whether or not the host can render anything.

## 3. The sandbox, which is two iframes

All view content **must** render in a sandboxed iframe. And when the host is itself a web page, it **must** wrap the view in an intermediate proxy, giving the double-iframe architecture.

![Three nested regions. The outermost is the host page. Inside it, on a different origin, sits the sandbox proxy iframe with allow-scripts and allow-same-origin. Inside that sits the view iframe carrying the server's HTML under a Content Security Policy built from the resource metadata. Arrows show the handshake order: sandbox-proxy-ready upward, sandbox-resource-ready downward, then ui/initialize and initialized between view and host, with the proxy forwarding every message that is not a reserved sandbox message.](diagrams/02-app-sandbox.svg)

*The middle frame exists for one reason: the host and the view must not share an origin.*

The rules, in order:

1. The host and the sandbox **must** have **different origins**.
2. The sandbox iframe **must** carry `allow-scripts` and `allow-same-origin`.
3. When it is ready, the sandbox sends `ui/notifications/sandbox-proxy-ready`.
4. The host answers with `ui/notifications/sandbox-resource-ready`, carrying the raw HTML.
5. The sandbox loads that HTML under a Content Security Policy (CSP) built from the resource's metadata, with restrictive defaults if there is none.
6. The sandbox forwards messages in both directions for every method that does not begin `ui/notifications/sandbox-`. It **should not** originate requests of its own.

Why two frames rather than one? Because `allow-same-origin` is what lets the inner document use ordinary web platform features, and a single iframe that is both same-origin with the host and running server-supplied script is not a sandbox at all. The middle frame donates an origin the host does not care about. The guarantees the specification lists are the ones that matter: no access to the parent Document Object Model (DOM), no access to the host's cookies or local storage, no parent navigation, and no script execution in the parent context.

One ordering rule catches implementers: **the host must not send any request or notification to the view before it has received the view's `initialized` notification.**

### Content security and permissions

The resource carries its own policy in `_meta.ui`. [snippets/apps_rules.py](snippets/apps_rules.py) builds a small dashboard server whose resource declares one application programming interface (API) origin, one content delivery origin, a clipboard permission and a border preference through the SDK's `ResourceCsp` and `ResourcePermissions`, and prints what `resources/list` carries:

```json
{
  "ui": {
    "csp": {
      "connectDomains": [
        "https://api.example.com"
      ],
      "resourceDomains": [
        "https://cdn.example.com"
      ]
    },
    "permissions": {
      "clipboardWrite": {}
    },
    "prefersBorder": true
  }
}
```

`connectDomains` becomes `connect-src`. `resourceDomains` becomes `img-src`, `script-src`, `style-src`, `font-src`, and `media-src`, and supports wildcard subdomains. `frameDomains` becomes `frame-src`, defaulting to `'none'` when omitted. `baseUriDomains` becomes `base-uri`, defaulting to `'self'`.

**Empty and omitted are the secure default.** If `ui.csp` is absent entirely, the host **must** apply this policy, as the Apps specification prints it:

```
default-src 'none';
script-src 'self' 'unsafe-inline';
style-src 'self' 'unsafe-inline';
img-src 'self' data:;
media-src 'self' data:;
connect-src 'none';
```

A host **may** restrict further but **must not** allow an undeclared domain, **must** block connections to undeclared domains, and **should** warn the user when a view asks for external access.

`permissions` maps to Permissions Policy features on the inner iframe: `camera`, `microphone`, `geolocation`, and `clipboard-write` (declared as `clipboardWrite`). Requesting one is not being granted one, and the specification says apps **should not** assume otherwise: a view feature-detects, and has a path for the answer being no.

## 4. The `postMessage` dialect

Between the view and the host there is a second JavaScript Object Notation Remote Procedure Call (JSON-RPC) channel that has nothing to do with the transports of [post 04](../04-transports/index.md). Its transport is `window.postMessage`. On it, the view behaves as a client and the host behaves as a server, often proxying to the real server behind it.

Thirteen methods carry the `ui/` prefix, plus the two reserved sandbox messages from section 3.

**Lifecycle.** `ui/initialize` (view to host, a request), `ui/notifications/initialized` (view to host), and `ui/resource-teardown` (host to view, a **request**, whose response the host should await).

**Requests, view to host.** `ui/open-link`, `ui/message`, `ui/request-display-mode`, and `ui/update-model-context`. The last two are the subtle ones. `ui/request-display-mode` asks to move between `inline`, `fullscreen`, and `pip`, and the result reports the mode that was actually set, which may not be the one requested. `ui/update-model-context` hands content to the model for future turns, and each call **overwrites** the previous one rather than appending.

**Notifications, host to view.** `ui/notifications/tool-input` (once, after initialization), `ui/notifications/tool-input-partial` (zero or more times while arguments are still streaming), `ui/notifications/tool-result`, `ui/notifications/tool-cancelled`, and `ui/notifications/host-context-changed`.

**Notifications, view to host.** `ui/notifications/size-changed` and `ui/notifications/initialized`.

Three distinctions in that list are worth memorizing, because they look alike and are not: `notifications/message` logs to the host, `ui/message` adds a message to the conversation and triggers a turn, and `ui/update-model-context` changes what the model sees next time without saying anything.

The partial-input notifications deserve a warning. Their arguments are described as "best-effort recovery of incomplete JSON, with unclosed structures automatically closed to produce valid JSON". A view **may** ignore them entirely, **must not** rely on them for anything critical, and **should** expect fields to appear and change between notifications.

### The handshake that survived

Here is the point that confuses everyone who learns the two specifications in the wrong order.

**Revision 2026-07-28 removed `initialize`. MCP Apps still has `ui/initialize`, and that is correct.** They are different handshakes on different channels. MCP's `initialize` ran between a client and a server over stdio or Hypertext Transfer Protocol (HTTP), and it is gone. `ui/initialize` runs between a view and a host over `postMessage`, and nothing in the core revision touches it.

The `protocolVersion` in an `McpUiInitializeResult` is likewise the **Apps** version, not the core one. Apps versions on its own cadence: it is at `2026-01-26` while core is at `2026-07-28`. Conflating those two numbers makes a debugging session much longer than it needs to be.

### Where the sources disagree: the Apps text predates the stateless revision

This is the part that matters more than the mechanism, and the plan of this series requires it stated.

When this series read them in full on 2026-07-26, both `specification/2026-01-26/apps.mdx` and the in-progress draft in the `ext-apps` repository mentioned **neither** `server/discover`, **nor** `2026-07-28`, **nor** multi round-trip requests (MRTR). Both still showed capability negotiation inside an `initialize` request. Their examples carried `"protocolVersion": "2024-11-05"` in the negotiation section and `"2025-06-18"` in the transport section, which is two different stale revisions inside one document.

What follows from that, precisely:

- **The mechanism is unchanged.** An `extensions` entry keyed `io.modelcontextprotocol/ui` with `{"mimeTypes": ["text/html;profile=mcp-app"]}` is still exactly right.
- **Only its location moved**, to per-request `_meta`, as section 1 printed.
- **The "register UI tool variants at connection time" pattern in the Apps text no longer maps to anything**, because there is no connection-scoped negotiated state. It has to become per-request branching.
- **`ui/initialize` is genuinely unaffected**, for the reason above. It needs no "fix".

On 2026-10-09 the SDK side was re-checked against `mcp==2.3.0`: its client declares the extension in every request's `_meta`, and its server reads that declaration per request (section 5). The Apps pages themselves were not re-read for this edition, so the stale examples are as of the July reading and are the first thing to recheck on the next revision.

There is one combination neither Apps document addresses at all: **MCP Apps together with the tasks extension.** Whether a UI-bound tool may return a `CreateTaskResult`, and what `ui/notifications/tool-result` is supposed to do for a task that completes four minutes later, is simply not written down. A server that needs that shape today is designing it, not implementing it.

## 5. The worked example, and what the SDK ships

The complete project is [code/24-mcp-app/](../../code/24-mcp-app/): one tool, one `ui://` resource, one widget, eleven tests.

**The Python SDK ships the server half of MCP Apps.** That is worth stating precisely, because [post 09](../09-tasks/index.md) had to report the opposite for tasks. In `mcp==2.3.0` the module is `mcp.server.apps`, and `snippets/apps_surface.py` imports four of its names:

```python
from mcp.server.apps import Apps, APP_MIME_TYPE, EXTENSION_ID, client_supports_apps
```

The script prints `Apps subclasses Extension: True (Pluggable extension interface for MCP servers (SEP-2133).)`, so `Apps` is an extension in the SEP-2133 sense, and passing it to `MCPServer(extensions=[apps])` does four things: it stamps `_meta.ui.resourceUri` on every tool registered through it, serves the `ui://` resource with the right MIME type, advertises `io.modelcontextprotocol/ui` in the server's capabilities, and refuses at construction time to publish a tool whose `resourceUri` has no matching resource. The project creates the instance with `apps = Apps()`. The tool, from `code/24-mcp-app/src/mcp_app_demo/server.py`:

```python
@apps.tool(resource_uri=APP_URI, title="World clock", annotations=READ_ONLY)
def world_clock(ctx: Context, zones: list[str] | None = None) -> ClockReadings:
    """Report the current time in several time zones.

    Args:
        zones: IANA time-zone names, such as `Europe/Berlin`. Defaults to a
            handful of common ones.
    """
    # Per-request branching, not startup branching. Under revision 2026-07-28
    # there is no connection-scoped negotiated state, so one server process
    # serves a UI-capable client and a text-only client on interleaved
    # requests. `client_supports_apps` reads this request's `_meta`.
    #
    # The branch here is deliberately small: the answer is identical either
    # way, and only the logging differs. A server whose answer changes shape
    # depending on the branch has made the UI load-bearing, which is the thing
    # graceful degradation forbids.
    log.info("MCP Apps negotiated on this request: %s", client_supports_apps(ctx))

    return _read(zones or DEFAULT_ZONES)
```

The resource and the server, from the same file:

```python
apps.add_html_resource(
    APP_URI,
    WIDGET_HTML,
    title="World clock",
    description="A table of current times, refreshable from inside the view.",
    # Nothing is fetched from anywhere. Declaring an empty policy is not the
    # same as declaring none: with `ui.csp` omitted the host applies its own
    # restrictive default, and being explicit documents the intent.
    csp=ResourceCsp(connect_domains=[], resource_domains=[]),
    prefers_border=True,
)

mcp = MCPServer(
    "world-clock",
    title="World clock",
    instructions=(
        "One tool, world_clock(zones), reporting the current time in the IANA "
        "time zones you name. The answer is complete in the text content; a "
        "host that supports MCP Apps additionally renders it as a small table."
    ),
    extensions=[apps],
)
```

`client_supports_apps(ctx)` reads **this request's** capabilities and returns `True` only when the client named both the extension and the MIME type. It belongs inside the handler, never at startup: one server process serves a UI-capable client and a text-only client on interleaved requests, and there is no connection to hang a decision on. [snippets/two_clients.py](snippets/two_clients.py) opens three clients on one server object at once (a plain one, one that declares Apps with the MIME type, and one that names the extension with empty settings), interleaves their calls, and prints the server's own log line for each:

```
plain        INFO world-clock: MCP Apps negotiated on this request: False
ui           INFO world-clock: MCP Apps negotiated on this request: True
half         INFO world-clock: MCP Apps negotiated on this request: False
plain again  INFO world-clock: MCP Apps negotiated on this request: False
```

The fourth line is the stateless rule in one line of output: the same server answered `True` two calls earlier, and remembered nothing. The interleaving shows the answer following the client; that it follows the request rather than the connection is how `client_supports_apps` is written in the SDK: it takes the request context and reads the capabilities carried in that request's `_meta`, nothing else. The interleaving shows the answer following the client; that it follows the request rather than the connection is how `client_supports_apps` is written in the SDK: it takes the request context and reads the capabilities carried in that request's `_meta`, nothing else. The interleaving shows the answer following the client; that it follows the request rather than the connection is how `client_supports_apps` is written in the SDK: it takes the request context and reads the capabilities carried in that request's `_meta`, nothing else.

Notice how small the branch is. The answer is identical either way, and only a log line differs. **A server whose answer changes shape depending on that branch has made the interface load-bearing**, which is precisely what section 1's degradation rule forbids and what [post 23](../23-multi-client/index.md) built a test around.

Here is the result the plain client received, in wire spelling. The script pins the project's clock to 2026-10-09 12:00 Coordinated Universal Time (UTC) so that every run prints the same times, and cuts the text block to 30 characters:

```json
{
  "_meta": {
    "io.modelcontextprotocol/serverInfo": {
      "name": "world-clock",
      "title": "World clock",
      "version": ""
    }
  },
  "content": [
    {
      "type": "text",
      "text": "{\n  \"captured_at\": \"2026-10-09..."
    }
  ],
  "structuredContent": {
    "captured_at": "2026-10-09 12:00",
    "readings": [
      {
        "zone": "UTC",
        "local_time": "2026-10-09 12:00",
        "utc_offset": "+0000"
      },
      {
        "zone": "Asia/Tokyo",
        "local_time": "2026-10-09 21:00",
        "utc_offset": "+0900"
      }
    ]
  },
  "isError": false,
  "resultType": "complete"
}
```

An ordinary `CallToolResult`. `resultType` is `"complete"`, not something new, and `serverInfo` sits in the result's `_meta` with an empty `version` because the server sets none. The extension adds no result shape at all, which is why a host that has never heard of it works. The script then prints `ui    result identical to the plain client's: True` and the same for `half`.

The text block deserves a precise description. The script reports `text block equals structuredContent serialized as indented JSON: True`: the SDK filled `content` with the JSON of the returned dataclass. That is a complete answer, and a model can read it, but it is not prose; a text-only host shows the reader JSON. A server that wants a sentence in `content` returns its own content blocks beside the structured data.

### What the SDK does not ship

**There is no Python view library, and there cannot be one.** The view is a browser document, so the client half of the `postMessage` dialect is JavaScript. The `@modelcontextprotocol/ext-apps` package provides an `App` class for it, and the Apps documentation is explicit that the class is a convenience rather than a requirement.

So [`widget.html`](../../code/24-mcp-app/src/mcp_app_demo/widget.html) writes the dialect out by hand: `apps_surface.py` counts 45 lines from `let nextId = 1;` to the end of the message listener. The three functions at its center:

```javascript
function post(message) {
  window.parent.postMessage({ jsonrpc: "2.0", ...message }, "*");
}

function request(method, params) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    post({ id, method, params });
  });
}

function notify(method, params) {
  post({ method, params });
}
```

And the handshake, further down the same file:

```javascript
request("ui/initialize", {
  appCapabilities: { availableDisplayModes: ["inline"] },
  clientInfo: { name: "World Clock App", version: "0.1.0" },
}).then(() => {
  notify("ui/notifications/initialized", {});
  reportSize();
});
```

Seeing it once is worth more than a library, for the same reason [post 03](../03-wire-protocol/index.md) showed the JSON before the decorator.

The one thing the project cannot test is the rendering, because that needs a browser. Everything else is asserted by its eleven tests: the `_meta.ui.resourceUri` on the tool, the MIME type on the resource, the CSP metadata, the capability advertisement, the refusal of a tool bound to a missing resource and of a non-`ui://` URI, and that a UI-declaring client and a plain one get the same readings.

### Which hosts support it

The extensions client support matrix, as this series read it on 2026-07-26, listed these hosts as supporting MCP Apps: Claude on the web, Claude Desktop, VS Code with GitHub Copilot, Microsoft 365 Copilot, Goose, Postman, MCPJam, ChatGPT, Cursor, Archestra.AI, and PostHog Code. The launch announcement six months earlier had named a much shorter list.

Two caveats on that list. The matrix is community-maintained through pull requests, so it lags. And on that date it tracked only MCP Apps and the two authorization extensions; re-read on 2026-10-09 it had added Skills over MCP, and tasks was still absent from it entirely, which is why [post 09](../09-tasks/index.md) could not say who implements tasks.

## 6. What is still open

Three gaps are worth naming, because a reader deciding whether to adopt MCP deserves to know what the protocol does not yet answer.

![Three lanes on a timeline. The left lane, shipped, holds the 2026-07-28 core and the stable extensions: MCP Apps and enterprise-managed authorization. The middle lane, moving, holds tasks, the draft client-credentials authorization extension, and the experimental extension repositories. The right lane, open, holds three items with no accepted proposal: tool-definition pinning, portable identity, and agent-to-agent delegation. A footer notes that the Extensions Track requires a working reference implementation in an official SDK before a proposal can even be reviewed.](diagrams/03-the-road-ahead.svg)

*Shipped, moving, and open. The third column is the honest answer to "is MCP finished?"*

**No tool-definition pinning.** Nothing in 2026-07-28 lets a client record what a tool's description and schema were yesterday and refuse to run a changed one today. A server can therefore ship benign tools, wait to be approved, and change the descriptions afterward, which is the attack usually called a rug pull ([post 19](../19-security/index.md), section 10). A host can defend itself locally, by hashing each tool definition it has approved and prompting again when the hash changes, but that is a host feature rather than a protocol guarantee: it varies by host, no server can rely on it, and nothing in `tools/list` helps. The proposal that would have standardized pinning, SEP-1766, never found a sponsor and was closed on 2026-06-24 with an invitation to resubmit, so nothing was moving on it when this series checked.

**No identity.** MCP has authorization ([post 20](../20-authorization/index.md)): a server can be an Open Authorization (OAuth) 2.1 resource server and validate a token for an audience that is itself. What it does not have is a notion of *who* is behind a request that survives across servers. There is no portable end-user identity, no delegation chain, and no way for a second server to know that the first one was acting for the same person. Deployments solve this outside the protocol.

**No agent-to-agent.** MCP connects a host to servers. It does not describe one agent calling another, negotiating a sub-task, or reporting back. Tasks gave long-running work a lifecycle, which is the nearest thing, but a task is still one server answering one client. Whether that belongs in MCP at all is an open question, not an oversight.

To that list add the two gaps this post has already flagged: the Apps specification's stale negotiation text, and the absence of any statement about Apps combined with tasks.

## 7. How to change any of this

The process is public, and the barrier is lower than most people assume, though not in the place they assume.

An extension goes through five steps. **Propose** a SEP in the main repository, typed **Extensions Track**, naming the working group and the extension maintainers. **Implement** it. **Review**, where the core maintainers have final authority. **Publish**, as a pull request adding the extension to an extension repository. **Adopt**, which is everyone else's decision, not the proposer's.

Step two is the one that surprises people:

> At least one reference implementation in an official SDK is REQUIRED before the SEP can be reviewed.

Not before it is accepted. Before it is **reviewed**. An idea with no code does not enter the queue. That single rule explains more about the shape of MCP's evolution than any governance document: the extensions that exist are the ones somebody was willing to build twice, once as prose and once as software. MCP Apps is the example at hand: section 5 imported its server half from the Python SDK.

Two more things follow from the framework. Iteration after acceptance needs no core-maintainer review, because repository maintainers own their extension and coordinate through their working group. And **promotion into core is optional and separate**, requiring its own Standards Track SEP. Plenty of extensions should never be promoted, and an industry-specific one probably never will be.

Three things SEP-2133 explicitly leaves unspecified, for anyone looking for a problem to work on: a mechanism for advertising an extension's schema, dependencies between extensions, and profiles that group extensions together.

There is a smaller way to contribute, too: the client support matrix is maintained by pull request, and it was out of date when this series read it. So was at least one page this post has had to contradict.

## 8. Where to go from here

This series opened with a copy-paste workflow and an integration count. Here is what a reader who has worked through it can now do.

**Read the wire.** Given a trace, name every field, say which `_meta` keys are required, tell a protocol error from a tool-execution error, and reproduce any of it with `curl`. That is the skill everything else rests on, because it is the one that makes somebody else's implementation debuggable.

**Build a server that other people's applications connect to.** Tools with schemas a model gets right, resources and prompts that are additive rather than load-bearing, elicitation through multi round-trip requests, and long work as tasks. Four projects' worth of it, tested in memory without a subprocess.

**Write the other side.** A client and a host are small programs, and a host is a loop around a model plus a permission gate. After writing both, no host behavior is mysterious any more.

**Deploy and publish it.** Statelessness turned MCP servers into ordinary web services, so the interesting work moved to authorization, observability, and cost. And publishing puts a server where the six configuration files of [post 23](../23-multi-client/index.md) can find it by name.

**Tell the difference between what the protocol guarantees and what it does not.** That was the job of [post 19](../19-security/index.md), and it is the most valuable thing here. Tool poisoning, line jumping, rug pulls, cross-server shadowing, the lethal trifecta: the specification's own security page names none of them, and a server author who knows the names can design against them.

The one thing this series has tried hardest to teach is a habit rather than a fact. **Check the revision.** Much of what is written about MCP describes a protocol with an `initialize` handshake, a session identifier, and a server-to-client request channel. None of those exist in 2026-07-28. The Apps extension's own specification, as section 4 showed, carries examples from two older revisions inside one file. Being able to notice that, in a document that looks authoritative, is worth more than any single mechanism in these twenty-four posts.

[Post 01](../01-what-is-mcp/index.md) claimed that MCP turns $N \times M$ integrations into $N + M$. [Post 23](../23-multi-client/index.md) wrote one server and six host configurations and found that what differs between hosts is configuration, not the messages. That is a good result for a protocol not yet two years old. It is also, honestly, the whole of it: MCP is not intelligent, it does not make data safe, and it adds nothing to a model. It means the integration written today still works in the application adopted next year.

Which leaves the part nobody else can do. The server worth building is the one that needs domain knowledge its author already has and somebody else would have to acquire.

## 9. Make it run: the project and the scripts behind this post

The project is the post's code. From inside `code/24-mcp-app/`:

```bash
uv sync --extra dev                    # once: the environment, with the test tools
uv run --extra dev pytest              # 11 passed
uv run python -m mcp_app_demo --http   # Streamable HTTP on 127.0.0.1:8000/mcp
uv run python -m mcp_app_demo          # stdio, what a desktop host spawns
```

```
tests\test_app.py ...........                                            [100%]

============================= 11 passed in 1.88s ==============================
```

The count is the result; the seconds vary by machine. The suite runs in memory, with no browser and no socket.

Four scripts under `snippets/` print every frame, result and log line quoted above. Each runs from the series root with no arguments in about two seconds, imports the project from `code/24-mcp-app/src` (apart from `apps_rules.py`, which builds its own server), connects an in-memory client, and needs no host and no network. The root environment pins `mcp[cli]==2.3.0` and `tzdata`, which the project depends on because Windows ships no time-zone database for `zoneinfo` to read.

```bash
uv run python posts/24-mcp-apps-and-frontier/snippets/wire_meta.py      # section 1: the per-request declaration and the server's capabilities
uv run python posts/24-mcp-apps-and-frontier/snippets/apps_surface.py   # sections 2 and 5: the tool, the resource, the module
uv run python posts/24-mcp-apps-and-frontier/snippets/apps_rules.py     # sections 3 and 10: CSP metadata, visibility, four refusals
uv run python posts/24-mcp-apps-and-frontier/snippets/two_clients.py    # sections 5 and 10: three clients, one server
```

The test that matters most cannot run here: the same tool call in a host that renders MCP Apps and in one that does not, with a widget in the first and a complete text answer in the second. The project's README gives the route the Apps documentation describes: serve over HTTP, expose the server through a tunnel, and add the tunnel's Uniform Resource Locator (URL) with `/mcp` on the end as a custom connector in Claude Desktop (custom connectors require a paid plan), or point the `examples/basic-host` of the `ext-apps` repository at the same URL locally. None of that was run for this post; the text-only half of the comparison is the plain client's result in section 5.

## 10. What can go wrong?

Each of these is printed by one of the scripts above.

**The declaration that names the extension and nothing else.** A host sends `io.modelcontextprotocol/ui` with an empty settings object, believing it has declared Apps. `client_supports_apps` requires the MIME type as well, so the server logs `MCP Apps negotiated on this request: False` for it, the `half` line of section 5. For this server nothing else changes; for one that branches on the check, that client is treated as text-only.

**A tool bound to a resource nobody registered.** The SDK refuses at construction, before any host connects, as `apps_rules.py` prints:

```
ValueError: Apps tool 'broken' binds resource_uri 'ui://nowhere/app.html', but no such resource is registered; add it with add_html_resource() or add_resource()
```

The same script prints the other three registration mistakes: a resource outside the scheme (`MCP Apps URIs must use the ui:// scheme, got 'https://example.com/app.html'`), a `ui://` resource declared as plain HTML (`MCP Apps resources are served as 'text/html;profile=mcp-app', got 'text/html'`), and a tool that sets `_meta["ui"]` itself (`Apps.tool() owns _meta['ui']; pass resource_uri=/visibility= instead of a 'ui' meta key`).

**An app-only tool the model can still see.** The server cannot hide a tool from the model; it can only mark it. `apps_rules.py` lists both of its tools, and the server returns the app-only one like any other:

```
show_dashboard     _meta.ui = {"resourceUri": "ui://dashboard/app.html"}
refresh_dashboard  _meta.ui = {"resourceUri": "ui://dashboard/app.html", "visibility": ["app"]}
```

A host that ignores `visibility` puts `refresh_dashboard` in front of the model. The rule is the host's to keep, so a tool that would be unsafe for the model to call must be safe in its own right.

**A failure that reports success.** `world_clock` answers an unknown zone with a row rather than an error: `isError: false`, and the reading `{"zone": "Mars/Olympus_Mons", "local_time": "unknown zone", "utc_offset": ""}`. That is the project's deliberate choice, since one bad zone should not fail the others, but a caller that checks only `isError` sees a successful call; the reading itself carries the failure.

## Common pitfalls

1. **Assuming an extension is negotiated once.** There is no handshake and no session; the client's `extensions` map arrives on every request, so a server reads it inside the handler, fresh, and remembers nothing, as the fourth log line of section 5 shows.
2. **Making the interface load-bearing.** A tool whose `content` says "see the widget" is broken on every host that cannot render one and useless to the model that called it; `content` must stand alone, and `structuredContent` is the extra.
3. **Trying to "fix" `ui/initialize` because MCP removed `initialize`.** It is a different channel, a different handshake and a different version number: `McpUiInitializeResult.protocolVersion` is the Apps version, `2026-01-26`, not the core one.
4. **Copying negotiation examples out of the Apps or extensions documentation.** Both still showed an `initialize` wrapper and stale protocol revisions when this series read them; the mechanism is right and the placement is not.
5. **Treating an extension's fields as trusted.** SEP-2133 says both parties should validate anything an extension introduces, so an extension widens the attack surface exactly as much as it widens the feature set.
6. **Waiting for the protocol to solve pinning, identity, or agent-to-agent.** None of the three has an accepted proposal, so a design that needs one of them builds it outside the protocol.

## Further reading

- Apps extension, the `ext-apps` repository, and its specification at revision 2026-01-26 (`specification/2026-01-26/apps.mdx`). Every normative Apps rule quoted here: the tool linkage, the `ui://` resource, the double-iframe sandbox, the CSP default, and the thirteen `ui/` methods. <https://github.com/modelcontextprotocol/ext-apps>
- SEP-1865, *"MCP Apps"* (2025), Extensions Track, status Stable (2026-01-26).
- SEP-2133, *"The Extensions framework"*, status Final. The definition, the naming rule, the opt-in-by-default requirement, the graceful-degradation clause, and the three things left unspecified.
- Specification, *"Versioning and compatibility"*, extension negotiation, revision 2026-07-28. The authoritative placement of an `extensions` declaration, against the stale `initialize` examples elsewhere. <https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning>
- Extensions index and the Extension Support Matrix (2026). The official and experimental extension repositories, the five-step Extensions Track process, and which hosts implement Apps. <https://modelcontextprotocol.io/extensions/overview> and <https://modelcontextprotocol.io/extensions/client-matrix>
- Model Context Protocol, *"MCP Apps"* (2026), the general-availability launch. The hosts supporting it at launch, a much shorter list than the matrix carried six months later. <https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/>
- SEP-1766, digest-pinned tool versioning (opened 2025-11-05, closed 2026-06-24, no sponsor). The pinning proposal of section 6.
- MCP Python SDK, release 2.3.0. `mcp.server.apps` with `Apps`, `ResourceCsp`, `ResourcePermissions` and `client_supports_apps`, and the `advertise` helper the scripts declare the extension with. <https://github.com/modelcontextprotocol/python-sdk>
- [code/24-mcp-app/](../../code/24-mcp-app/). The complete project, with the tests run in section 9.

Full citations are in [REFERENCES.md](../../REFERENCES.md).

## What to read next

This is the last post of the series. The next step is outside it: the smallest tool a team already wishes an assistant could call, built with [code/05-first-server/](../../code/05-first-server/) as the skeleton, and then the specification itself at revision 2026-07-28 (<https://modelcontextprotocol.io/specification/2026-07-28/basic>), which is shorter than this series and now readable without a guide. Two posts are worth a second look first.

- **[Post 23 - Project 4: One server, every client](../23-multi-client/index.md):** the configuration file for whichever host that first server goes into, and the degradation test that keeps it honest on hosts that support only tools.
- **[Post 01 - What MCP is, and the problem it solves](../01-what-is-mcp/index.md):** the $N \times M$ argument reads differently after twenty-three posts, and it is the shortest statement of what the series has been building.
