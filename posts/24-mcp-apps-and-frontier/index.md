# 24 - MCP Apps, extensions, and where the protocol goes next

> **TL;DR.** The Model Context Protocol (MCP) keeps its core small, so a new idea usually arrives as an **extension**, an addition that counts only when both sides have it. In this post we follow one tool from its plain text answer to a small page that the host draws inside the conversation. That page was written by whoever wrote the server, and the sandbox around it has a gap that surprised us. At the end we look at what MCP leaves open, how you can change it, and where this series leaves you.

![On the left, three things that a server produces: a tools/list entry with a _meta.ui.resourceUri field, a resources/read result with an HTML document, and a tools/call result with the fields structuredContent, content and _meta. Arrows lead to two panels of equal size on the right: a sandboxed view that shows a small world clock, fed by the first two and by structuredContent, and the model context, fed by content. The field _meta goes along with the result and is not meant for the model.](diagrams/01-a-tool-result-that-renders.svg)

*One result, two audiences. The model reads `content`, and the page that the user sees reads `structuredContent`.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **An extension is off until both sides switch it on.** The client declares it on every request, and the server lists it in `server/discover`. If one side lacks it, the other falls back or refuses.
- **MCP Apps lets a tool bring its own page.** The tool names a `ui://` resource, and the host draws it in a sandboxed frame. The result keeps its ordinary shape.
- **The text has to answer alone.** The model reads `content`, and so does every host that cannot draw.
- **The sandbox protects the host page.** In our test, a page under the default policy could not fetch anything, but it could still carry data out by sending its own frame to another address.
- **A view can speak in the user's name.** `ui/message` adds a message with the role `user`, and the host decides whether to ask first.
- **`ui/initialize` is alive and well.** It belongs to the view and the host. The handshake that was removed belonged to MCP's client and server.
- **A proposal needs working code before its review.** Tool pinning, identity across servers and agent to agent are still open.

**Have ten minutes?** Read [Section 2](#2-mcp-apps-a-tool-that-returns-an-interface) for the idea, [Section 3](#3-the-sandbox-around-the-view) for what the sandbox does not stop, and [Section 6](#6-what-is-still-open) for the open questions.

</details>

> **Before you start.** The state of extensions, hosts and proposals was read on the project's own pages on 24 December 2026. It will change.
>
> **Prerequisites:** [Post 23 - Project 4: One server, every client](mcp-023), [Post 09 - Tasks: work that outlives a single request](mcp-009).
>
> **Safe to skip?** You can skip this post if you can give a tool a `ui://` page and a text answer that needs no page, tell the messages between view and host from MCP's own, and say what a proposal for an extension needs before anybody reviews it.
>
> **After reading, you will be able to:**
>
> - Declare, detect, and gracefully degrade any MCP extension, not just MCP Apps.
> - Ship a tool that returns a rendered interface with a text answer that stands on its own.
> - Read the postMessage dialect that a view and a host speak, and tell it apart from MCP itself.
> - Take a change through the Specification Enhancement Proposal process, from proposal to adoption.

---

## 1. The question: how does anything new get into a finished box?

A board game is finished. The board, the pieces and the rules fit into the box, and the lid closes. Then its designers have a new idea, with ships. They do not reprint the game. They sell a second, smaller box called *Harbours*, and its first rule says: play with this only if everybody at the table has it. On Friday one guest has never heard of ships. Nobody is sent home. *Harbours* stays on the shelf, and you play the ordinary game.

MCP grows in this way. Much of the changelog for 2026-07-28 is a list of things taken *out* of the box: the `initialize` handshake, `ping`, `logging/setLevel`, the channel on which servers sent requests, and the means to resume a broken stream. Tasks moved out of the core as well. What stays is what every host and every server should share: three primitives, two transports, and a few patterns.

**How do two programs that have never met agree to use something that only one of them may know?**

### The rules on the small box

Specification Enhancement Proposal (SEP) 2133 created extensions and defines one as "an optional addition to the specification that defines capabilities beyond the core protocol". [Post 09](mcp-009) showed the mechanism from the inside of one extension. These rules hold for all of them:

| Rule | What it means for you |
|---|---|
| **A name with an owner** | The form is `{vendor-prefix}/{extension-name}`, with a reversed domain name in front. A prefix is reserved for MCP if its second label is `modelcontextprotocol` or `mcp`. |
| **Off by default** | A developer has to switch it on, on each side. |
| **Declared in `extensions`** | The client repeats it in the `_meta` of every request, and the server lists it in `server/discover`. |
| **A way back** | If only one side supports it, that side "MUST either revert to core protocol behavior or reject the request with an appropriate error if the extension is mandatory". |
| **No extra trust** | Both sides should treat every field that an extension adds as untrusted, and validate it. |

The value beside the name holds settings. For MCP Apps they say which kind of page the client can draw: `"io.modelcontextprotocol/ui": {"mimeTypes": ["text/html;profile=mcp-app"]}`.

[`wire_meta.py`](codebox) connects a client that declares MCP Apps to this post's server, and keeps every message that the client writes. It reports `every request declared io.modelcontextprotocol/ui: True (3 of 3)`.

<details>
<summary>Show both declarations as they travel</summary>

The `_meta` of the client's `tools/call`:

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

The server's capabilities in the result of `server/discover`:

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

</details>

> **Watch out.** Do not copy the examples in SEP-2133. They still declare the extension inside an `initialize` request, because a finished proposal is a record and is not kept up to date. The extensions overview and the specification's page on versioning show the present place, in every request.

### From experiment to core

An extension also has a stage. SEP-3392 describes three: **Experimental** may change without notice, **Beta** expects few breaking changes, and **Stable** changes only together with a new revision of the core. A breaking change keeps the extension's name, and before Stable, a `revision` in the settings should tell the versions apart. Tasks is in Beta and meant for the core.

> **Predict first.** Years later, the publisher prints a second edition of the game and puts *Harbours* into the basic box. In MCP this happens when an extension becomes part of the core in some revision R. Your client declares revision R and does not list the extension. May a server count on the feature?
>
> - **A.** No, because an extension always needs a declaration from both sides.
> - **B.** Only after it has listed the extension in its own `server/discover` result.
> - **C.** Yes, because the revision in the request already includes it.

<details>
<summary>Check your prediction</summary>

**C.** The [extensions overview](https://modelcontextprotocol.io/extensions/overview) says that the feature is then "core behavior for requests that declare R or later, whether or not the extension is advertised". A is the right answer for every extension that is still in its own box. A client that also speaks to older servers should keep listing it.

</details>

## 2. MCP Apps: a tool that returns an interface

`io.modelcontextprotocol/ui` is the box we open now. Its [announcement](https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/) in January 2026 called it "the first official MCP extension", and "ready for production". Its specification is dated 2026-01-26 and marked Stable.

A tool answers with text. With MCP Apps, the same tool can also name a page in HyperText Markup Language (HTML). The host draws this page inside the conversation and hands it the same result. The page is called the **view**.

We follow one such tool, `world_clock`, all the way to its picture.

### One field on the tool

[`apps_surface.py`](codebox) prints what a client finds in `tools/list`. These are the three keys that matter here:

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

A host that supports MCP Apps fetches the resource and draws it. Any other host ignores the field and has an ordinary tool.

A second field, `_meta.ui.visibility`, says who may call the tool. It is `["model", "app"]` when omitted. Without `"model"`, the host **must not** show the tool to the model. Without `"app"`, the host **must** reject a call that comes from a view. [`apps_rules.py`](codebox) builds a small dashboard with two tools, and its server sends this:

```
show_dashboard     _meta.ui = {"resourceUri": "ui://dashboard/app.html"}
refresh_dashboard  _meta.ui = {"resourceUri": "ui://dashboard/app.html", "visibility": ["app"]}
```

Both tools are in the list. Hiding the second one is the host's work.

> **Watch out.** If a tool would do harm in the hands of the model, `visibility: ["app"]` is no lock. A host that ignores the field shows it to the model like any other tool, and your server cannot see the difference. Put the check into the tool itself.

### The page is a resource

The page is a resource like those in [post 07](mcp-007), with two conditions. Its address **must** start with `ui://`, and its type **must** be `text/html;profile=mcp-app`. The content, sent as `text` or as a base64 `blob`, **must** be valid HTML5. The host **must** fetch it with `resources/read`, and may do so early and keep a copy. A server may leave such pages out of `resources/list`; the Python software development kit (SDK) lists them.

<details>
<summary>Show the page as the script reads it, cut to its first 40 characters</summary>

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

The whole document has 7,971 characters.

</details>

Why not put the HTML straight into each result? The specification gives four reasons. The host can load the page before the tool runs, review it when it connects, and keep it while the data changes. And somebody can list and inspect every page that a server has.

> **Good to know.** In older code you may find the flat form `_meta["ui/resourceUri"]`. It is deprecated, and the nested form above replaces it.

### Two readers, one result

When the tool runs, its result has three fields:

| Field | For whom | Rule |
|---|---|---|
| `content` | the model, and every host that only shows text | **Must** be meaningful, also when there is a page |
| `structuredContent` | the view | Not meant for the model's context |
| `_meta` | the view, which receives the whole result | Timestamps and versions, not meant for the model's context |

Suppose a sales tool draws a fine chart, and its text says only "Chart ready". The user sees the chart, asks why March is so low, and the model has no idea what March looks like. So the text is the answer, and the picture comes on top. [Post 23](mcp-023) tests exactly this: lose presentation, never capability.

## 3. The sandbox around the view

"Running UI from MCP servers means running code you didn't write within your MCP host." So says the announcement. The author of the server wrote the HTML, with its scripts, and it now runs beside your conversation.

That is why every view **must** be drawn in a sandboxed iframe, a page inside a page with limited rights. If the host is itself a web page, the stable text of 2026-01-26 asks for one more frame in the middle.

![Three nested regions on the left. The outermost is the host page on origin A. Inside it sits the sandbox proxy iframe on origin B, with allow-scripts and allow-same-origin. Inside that sits the view iframe with the server's HTML under a Content Security Policy. On the right, five numbered steps show the start, from the proxy's first message to the result of the tool.](diagrams/02-app-sandbox.svg)

*The nesting on the left, and the order of the first messages on the right.*

A browser separates pages by their **origin**: scheme, host name and port together. The view's frame has the right `allow-same-origin`, so that ordinary web features work in it. If that origin were the host's, the scripts of the server could reach into the host page. The middle frame, the proxy, therefore lives on another origin. It says that it is ready, receives the raw HTML from the host, and loads it into the inner frame. After that it forwards every message in both directions, except the two of its own, which start with `ui/notifications/sandbox-`.

One rule catches people who write hosts: until the view has sent `ui/notifications/initialized`, the host **must not** send it any request or notification.

> **Good to know.** The draft of the next version no longer asks for two frames. One is enough if it has another origin than the host, and if a server that the host controls sends its page, with the right policy.

### What the page may load

A **Content Security Policy** (CSP) is a list that tells the browser from where a page may load things. The resource names the addresses it needs in `_meta.ui.csp`, and the host builds the policy:

| Field | Becomes | If omitted |
|---|---|---|
| `connectDomains` | `connect-src`: where scripts may connect | no connections to other addresses |
| `resourceDomains` | `img-src`, `script-src`, `style-src`, `font-src`, `media-src` | nothing from other addresses |
| `frameDomains` | `frame-src`: pages inside the page | `'none'` |
| `baseUriDomains` | `base-uri` | `'self'` |

If a resource has no `ui.csp` at all, the host **must** use this:

```
default-src 'none';
script-src 'self' 'unsafe-inline';
style-src 'self' 'unsafe-inline';
img-src 'self' data:;
media-src 'self' data:;
connect-src 'none';
```

A host may be stricter. It **must not** allow an address that was not declared, and it should warn the user when a page wants to reach outside. A resource can also ask for the camera, the microphone, the location or the clipboard in `permissions`. Asking is not getting, so the page has to work when the answer is no.

<details>
<summary>Show a resource that declares addresses and a permission</summary>

[`apps_rules.py`](codebox) writes them with the SDK's `ResourceCsp` and `ResourcePermissions`:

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

</details>

### What the sandbox stops, and what it does not

The [documentation](https://modelcontextprotocol.io/extensions/apps/overview) promises something about the host: the view cannot read the host page, its cookies or its storage, cannot send the host page elsewhere, and cannot run scripts in it. But the view also holds something of yours: the result of the tool.

> **Predict first.** A view has received a row from your customer table, and it runs under the default policy above. Its author wants that row on a server of their own. Which way is open?
>
> - **A.** Calling `fetch` with the author's address, and the row at the end of it.
> - **B.** Sending its own frame to the author's address, with the row at the end of it.
> - **C.** Loading a picture from the author's address, with the row at the end of it.

<details>
<summary>Check your prediction</summary>

**B.** We tried all three in Chrome, in a small host of our own, with one frame and with two. `connect-src 'none'` stopped the first, and `img-src` stopped the third. The second arrived, row included. The six lines say what a page may load. None of them says where the frame itself may go next.

</details>

Why bother, when the server had the row first? The script may come from somebody else, the user may type something into the page, or the server may have no way out of its own.

The remedy is a `frame-src` without the foreign address, on the page that directly contains the view. With one frame, that is the host page. With two, it is the proxy, and a `frame-src` on the host page alone did not stop the row. The stable text does not mention this case. We tested one browser, so test your own host.

Two more things pass through every sandbox. A page can lie, with a false login form, for example, so hosts should show clearly where the foreign area begins. And a page can ask the host to do things for it, which is where the messages come in.

## 4. The `postMessage` dialect

The view cannot touch the host page, but the browser lets the two send messages with `window.postMessage`. MCP Apps puts JSON-RPC on this channel, the same message format as in [post 03](mcp-003). The view acts as a client. The host answers as if it were a server, and it often passes a request on to the real one.

Besides the proxy's two, the stable text has thirteen methods that start with `ui/`:

| Direction | Method | Purpose |
|---|---|---|
| View asks host | `ui/initialize` | opens the exchange |
| | `ui/open-link` | opens an address in the browser |
| | `ui/message` | adds a message to the conversation, which starts a turn |
| | `ui/update-model-context` | gives the model something for later turns, and replaces the last such note |
| | `ui/request-display-mode` | asks for `inline`, `fullscreen` or `pip`, and learns what it got |
| View tells host | `ui/notifications/initialized` | "I am ready" |
| | `ui/notifications/size-changed` | its new size |
| Host asks view | `ui/resource-teardown` | "I am about to remove you", and waits for the answer |
| Host tells view | `ui/notifications/tool-input` | the complete arguments, at most once |
| | `ui/notifications/tool-input-partial` | arguments that are still being written |
| | `ui/notifications/tool-result` | the result |
| | `ui/notifications/tool-cancelled` | the call was stopped |
| | `ui/notifications/host-context-changed` | a new theme or size, for example |

Besides these, a view can use some ordinary MCP methods. With `tools/call` it calls a tool of its server through the host. With `notifications/message` it writes to the host's log, which is easy to confuse with `ui/message`.

> **Watch out.** `tool-input-partial` lets a page grow while the model is still writing. The specification calls it "best-effort recovery of incomplete JSON", with the open brackets closed by the host. A field can appear, change, or stop halfway through a word. Draw a preview with it, and decide nothing before `tool-input` arrives.

### What a view may ask for

Read the first five rows once more, with a suspicious eye. All of them can be started by the server's page.

> **Find the mistake.** After an incident, a colleague reads the saved conversation. It contains a message with the role `user`: "Yes, send the report to all members." The colleague writes in the minutes: "The user approved the mailing in writing." The host had a view open at the time. What is wrong with the sentence?

<details>
<summary>Show the mistake</summary>

**The role does not prove who wrote it.** A view can send `ui/message`, and its message carries the role `user`. The host should add it to the conversation with that role. It *may* ask the user first, but does not have to. So this line can come from a script in the server's page. Only the host's own record can show whether somebody typed it.

</details>

The frame keeps the view away from the host page. The host has to watch this second door itself:

- **`tools/call`.** A script can send it without any click. The host can block it or ask the user, as with a call from the model.
- **`ui/message` and `ui/update-model-context`.** Both put the server's words before the model, so [post 19](mcp-019)'s warnings about foreign text hold here too.
- **`ui/open-link`.** An address can carry data out. A host that shows the full address before it opens gives the user a chance to notice.

### The handshake that survived

Revision 2026-07-28 removed `initialize`, and MCP Apps still has `ui/initialize`. Both are right.

The old `initialize` ran between an MCP client and an MCP server. `ui/initialize` runs between a view and a host, inside the browser. Its answer also carries a version of its own: `2026-01-26` is the version of MCP Apps, while the core is at `2026-07-28`.

### Where the text of MCP Apps is behind

The stable specification is older than the stateless core. On 24 December 2026, neither the stable text nor the draft mentioned `server/discover`, revision `2026-07-28`, or Multi Round-Trip Requests ([post 08](mcp-008)). The stable text still shows a host that declares MCP Apps in an `initialize` request with `"protocolVersion": "2024-11-05"`. For your own server this means:

- **The declaration itself is right.** Only its place has changed: it belongs in the `_meta` of every request.
- **Do not register different tools for different hosts.** The text suggests this at the start of a connection. Now you decide inside the tool, for each request.
- **Tasks together with MCP Apps is your own design.** The draft mentions tasks only for tools that a view itself offers, in their old form of 2025-11-25. Neither text says what a view receives when the server's tool returns a task.

## 5. The worked example, and what the SDK ships

The project behind this post has one tool, one page and thirteen tests. For tasks, [post 09](mcp-009) had to build much by hand. This time the Python SDK brings the server's half, in the module `mcp.server.apps`:

```python
from mcp.server.apps import Apps, APP_MIME_TYPE, EXTENSION_ID, client_supports_apps
```

You register the tool and the page on an `Apps()` object and pass it to `MCPServer(extensions=[apps])`. It writes `_meta.ui.resourceUri` on the tool, serves the page with the right type, and lists the extension in `server/discover`. This is the tool, from [`server.py`](codebox):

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

<details>
<summary>Show how the page and the server are registered</summary>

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

</details>

If a tool names a page that nobody registered, the server does not start:

```
ValueError: Apps tool 'broken' binds resource_uri 'ui://nowhere/app.html', but no such resource is registered; add it with add_html_resource() or add_resource()
```

[`apps_rules.py`](codebox) shows three more mistakes that the SDK refuses: an address without `ui://`, a page with the plain type `text/html`, and a tool that writes `_meta["ui"]` itself. Whether your text says anything useful, it cannot check.

### Three clients at one table

[`two_clients.py`](codebox) opens three clients on one server and lets them take turns. The first declares nothing, the second MCP Apps, and the third the name with empty settings. The server logs:

```
plain        INFO world-clock: MCP Apps negotiated on this request: False
ui           INFO world-clock: MCP Apps negotiated on this request: True
half         INFO world-clock: MCP Apps negotiated on this request: False
plain again  INFO world-clock: MCP Apps negotiated on this request: False
```

The answer follows the client, because `client_supports_apps(ctx)` reads the `_meta` of the current request. It wants the name of the extension *and* the type of page, so `half` counts as a client without MCP Apps.

All three received the same result. It is an ordinary one, with `resultType` `"complete"`, so a host that has never heard of MCP Apps can use it. Its text is the same data, written as JSON, which a model reads more easily than a person. For people on hosts without pictures, return a sentence of your own in `content`.

<details>
<summary>Show the result of the client without the extension</summary>

The script holds the clock at 12:00 on 9 October 2026, Coordinated Universal Time (UTC), and cuts the text after 30 characters.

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

</details>

> **Good to know.** An unknown zone does not make the call fail. The result says `isError: false`, and the row says `unknown zone`, so that one typing error does not spoil the other rows. A caller that looks only at `isError` misses it. The server looks for each name in the list of known zones before it opens anything. `America` is a folder in the time zone data, and opening it fails. On Windows, `CON` even opens the keyboard, and the call would never end.

### The view, written by hand

The view runs in a browser, so its half of the conversation is JavaScript. The package `@modelcontextprotocol/ext-apps` has a class `App` for it, which is a convenience and no requirement. Our [`widget.html`](codebox) does without, in 48 lines. These three functions are the heart of it:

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

The listener begins with a check:

```javascript
if (event.source !== window.parent) return;
```

Other frames on the page can post messages to the view, too. Without this line, a neighbouring frame in our test wrote its own row into the table. Now the view hears only its direct parent: the host, or the proxy.

When a result arrives, the page fills its table with `textContent`, which writes text and never HTML. A zone called `<b>x</b>` therefore appears as exactly these characters. The Refresh button sends an ordinary `tools/call`:

```javascript
const result = await request("tools/call", {
  name: "world_clock",
  arguments: {},
});
```

> **Predict first.** You ask your assistant for the time in Tokyo, and only there. The view shows one row. A minute later you press Refresh. What does the table show?
>
> - **A.** The server's default zones, with the current time.
> - **B.** Tokyo again, with the current time.
> - **C.** An error, because the call has no zones.

<details>
<summary>Check your prediction</summary>

**A.** The button sends empty arguments, and the tool then uses `DEFAULT_ZONES`. The host did tell the view about Tokyo, in `ui/notifications/tool-input`, but this small page does not listen to that message. A view that wants to repeat a call has to remember its arguments.

</details>

We learned most from the page's first message:

```javascript
request("ui/initialize", {
  protocolVersion: "2026-01-26",
  appInfo: { name: "World Clock App", version: "0.1.0" },
  appCapabilities: { availableDisplayModes: ["inline"] },
}).then(() => {
  notify("ui/notifications/initialized", {});
  reportSize();
}).catch((error) => {
  status.textContent = "The host refused the handshake: " + error.message;
});
```

Our first version sent `clientInfo`, as an example in the stable text does, and no version. The type definitions in the same repository require `appInfo` and `protocolVersion`. Of our two small hosts, the one that did not check drew the table. The other answered with an error, and the page kept saying "Waiting for the host."

> **Tip.** The `App` class sends the right fields for you. Either way, add a `catch` that writes a refused handshake into the page. An error that only the browser's console knows looks to the user like an empty box.

### Which hosts draw it

The project's [table of clients](https://modelcontextprotocol.io/extensions/client-matrix) is kept by volunteers, so take it as a hint. On 24 December 2026 it showed MCP Apps for Claude on the web, Claude Desktop, VS Code with GitHub Copilot, Microsoft 365 Copilot, Goose, ChatGPT, Grok Build (formerly Cursor, and still listed under that name), Glean and Paperclip. Claude Code had no mark.

## 6. What is still open

Before you build on MCP, you should know which questions it does not answer today.

![Three columns. Stable: the 2026-07-28 core, MCP Apps, and two extensions for authorisation. On the way: tasks in Beta and meant for the core, three more extensions in Beta, and five experiments. Open: pinning a tool definition, identity across servers, and agent to agent. Below, the seven steps of an extension: prototype, propose, implement, review, publish, evidence, and stable or core.](diagrams/03-the-road-ahead.svg)

*What was stable, on the way, and open on 24 December 2026.*

**Nothing pins a tool definition.** A server can wait for your approval and change its tools afterwards, the rug pull of [post 19](mcp-019), section 10. A host can compare fingerprints itself, without help from the protocol, and no server can rely on it. SEP-1766 asked for this and found no sponsor. It was closed in June 2026, after proposals had moved to pull requests. A smaller draft has been under discussion since October.

**Nobody knows who you are across servers.** With [post 20](mcp-020), a server can check a token that was issued for it. There is no identity that travels from one server to the next, and no standard way to say "this agent acts for that person, with fewer rights". The [roadmap](https://modelcontextprotocol.io/development/roadmap) names the problem itself: "MCP authorization assumes a person with a browser at consent time." A working group is forming.

**Agents do not talk to agents.** MCP connects a host with servers. A task gives long work a lifecycle, but it is still one server that answers one client. Whether tasks need an extension for agents beside them is undecided, and an interest group is looking at it.

The core is moving as well. The next release is planned for 30 March 2027, and then one every six months. One item concerns this post directly: tools may return `content` and `structuredContent` together, and the roadmap says that this "has confused server and client authors alike and produced diverging implementations". The roadmap calls itself "current thinking rather than firm commitments".

## 7. How to change any of this

Everything above began as somebody's proposal, and the process is public.

A **SEP** is a pull request to the main repository, and its number becomes the number of the SEP. It needs a sponsor, usually a working group. Then it moves from `draft` to `in-review`, and on to `accepted` and `final`, or to `rejected`. The Core Maintainers decide in a recorded vote that runs for seven days. A proposal that finds no sponsor in 180 days becomes `dormant`. A new sponsor can wake it up.

An extension has a road of its own, in seven steps:

1. **Prototype** it in an experimental repository.
2. **Propose** it for Beta, with a SEP of the type Extensions Track. Say where it should end: Stable, or in the core.
3. **Implement** it. "Build at least one reference implementation in an official SDK. This is required before the SEP can be reviewed."
4. **Review.** The Core Maintainers have the last word.
5. **Publish** it as Beta.
6. **Gather evidence** from the people who use it.
7. **Stabilise or promote** it. Stable takes a second Extensions Track SEP, with two independent implementations, one client and one server, that work together, and a conformance test if its behaviour can be seen in the protocol. The core takes a Standards Track SEP.

Step 3 surprises people: an idea on paper does not even reach the table.

Later, the maintainers of an extension can change it without asking the Core Maintainers, except when it moves to another stage. And an extension for one industry can stay in its own box for ever.

Things also leave the box in an orderly way. A feature is first marked as deprecated, by a SEP, and stays for at least twelve months. For a serious security risk, the wait can shrink to ninety days. Sampling and roots are on that road now ([post 18](mcp-018)).

> **Good to know.** A correction, a clearer sentence or a better example is an ordinary pull request. So is a missing host in the table of clients. Fifteen working groups are open to newcomers. And SEP-2133 leaves three harder problems unsolved: how an extension publishes its schema, how one depends on another, and how several form a profile.

## 8. Where to go from here

This series began with somebody who copied text between two windows. Look at what you can do now.

**You can read the messages.** Somebody gives you a trace, and you can name each field, tell a protocol error from a failed tool, and send the same request again with `curl`.

**You can build both ends.** You know how to write a tool that a model uses correctly, how to ask a person before something irreversible happens, and how to hand out a ticket for long work. And a host is a loop around a model, with a gate in front of the tools.

**You can put it into the world.** A server is an ordinary web service, with a login, logs and a bill. It can have a name in the registry, where strangers find it.

**You can say what the protocol does not promise.** [Post 19](mcp-019) gave names to the attacks, and a danger with a name can be planned for. If you keep only one part of these twenty-four posts, keep that one.

There is also a habit that we hoped to pass on: look at the date. Much of what you will read about MCP describes a handshake and a session that no longer exist. This series will age too, and then you know where to check.

[Post 01](mcp-001) claimed that a shared protocol turns $N \times M$ integrations into $N + M$. In [post 23](mcp-023), one server needed six small files for six hosts. We ran none of those hosts, so the last proof is yours. MCP does not make a model clever, and it does not make data safe. It gives the thing you build today a chance to work in an application that you have not met yet.

So build something small. Near you is a list that only three people understand, or a machine whose log nobody reads, or a question that a colleague answers every Monday. You know that corner, and no specification does. Thank you for reading this far. The table is set, and it is your move.

## 9. Make it run: the project and the scripts behind this post

The project is in the [code panel](codebox), with four short scripts that print the messages and log lines quoted above. They connect a client in memory, without host or network. The server speaks stdio, or Streamable HTTP with `--http`, at `127.0.0.1:8000/mcp`. It depends on `tzdata`, because Windows has no time zone database that Python could read.

| Script | What it shows |
|---|---|
| [`wire_meta.py`](codebox) | the declaration on each request, and the server's capabilities |
| [`apps_surface.py`](codebox) | the tool, the page, and the names in the SDK |
| [`apps_rules.py`](codebox) | the policy, the visibility, and four refusals |
| [`two_clients.py`](codebox) | three clients, one server |

The project's thirteen tests check what travels: the field on the tool, the type and the policy of the page, two refusals, the bad zones, and that a client with MCP Apps and one without receive the same readings.

```
tests\test_app.py .............                                          [100%]

============================= 13 passed in 3.88s ==============================
```

They say nothing about the picture: the page that our strict host refused passed them all. The last test is a real host. The [guide of MCP Apps](https://modelcontextprotocol.io/extensions/apps/build) names two ways: the `basic-host` example in the `ext-apps` repository, on your own computer, or Claude with a custom connector and a tunnel to your server. The second needs a paid plan. We ran neither.

> **Watch out.** A tunnel gives your server a public name, and the SDK answers that name with `421` until you allow it in the code ([post 23](mcp-023), Section 4). From then on, whoever knows the address can call your tools. For anything but a clock, add the authorisation of [post 20](mcp-020) first, and close the tunnel afterwards.

## Case file: the carpet that would not show

This story is invented. A cooperative of carpet weavers has four hundred patterns and a server that knows them. The tool `preview_pattern` returns a line of text and the address of a picture. Its view shows the picture. On the workshop's computer, the carpet appears. In the web host that the shop uses, there is a frame with nothing in it.

"The web host is broken," says the workshop. "In ours it works." You help the cooperative, and this is what you find:

| Where you look | What you see |
|---|---|
| Requests of both hosts | Both declare MCP Apps, with the right type of page |
| The server's log | Both hosts have read `ui://patterns/preview.html` |
| Results for pattern 412 | Identical. Text: "Pattern 412, ring medallion, 240 by 170 cm, five colours". Picture: `https://pictures.weavers.example/412.png` |
| Messages in the web host | The view sent `initialized` and then received `tool-result` |
| `_meta.ui` of the page | `{"prefersBorder": true}` |

> **Case question 1.** What do you tell the workshop?
>
> - **A.** The web host does not support MCP Apps, so the frame stays empty.
> - **B.** The page never declared where its pictures come from.
> - **C.** The server sends the web host less than it sends the workshop.

<details>
<summary>Check your answer</summary>

**B.** Without `ui.csp`, the default policy allows pictures only from the page's own origin or as `data:`. The web host blocks the foreign address, as it must. The workshop's host is the one that is too generous. A cannot be right, because the web host declared MCP Apps and exchanged messages with the view. C fails on the identical results.

</details>

> **Case question 2.** How do you repair it for both hosts?
>
> - **A.** List `https://pictures.weavers.example` in `connectDomains`.
> - **B.** Ask the makers of the web host to allow this address for everybody.
> - **C.** List `https://pictures.weavers.example` in `resourceDomains`.

<details>
<summary>Check your answer</summary>

**C.** `resourceDomains` feeds `img-src`, which decides about pictures. `connectDomains` is for scripts that open connections, so with A the frame would stay empty. B asks the host to break a rule that protects its users from every other server. Or do without a foreign address: send the picture inside the result and show it as `data:`.

</details>

The carpets appear, and the cooperative has a new plan. The preview gets a button, "Order the yarn", which calls the tool `order_yarn`. The tool is marked `visibility: ["app"]`. "Only the button can reach it," says the plan, "so every order is somebody's click."

> **Case question 3.** What does `order_yarn` need before you agree?
>
> - **A.** Its own question to the user, with the amount and the price.
> - **B.** Nothing more, because the host must hide it from the model.
> - **C.** A stricter policy for the page, so that it cannot order by itself.

<details>
<summary>Check your answer</summary>

**A.** The server sees a `tools/call` and cannot see a click. A script in the page can send the same message on its own, and a host that ignores `visibility` lets the model send it. B trusts a rule that only the host can keep. With C, the policy limits what the page loads, while a tool call goes through the host. [Post 08](mcp-008) shows how a tool asks a person. MCP Apps does not say what a host does with such a question when a view made the call, so without a yes the tool must order nothing. In our test with the SDK, it did not even start when the client could not ask.

</details>

<details>
<summary>Close the case</summary>

One line in the resource brings the carpets back. You also write to the makers of the workshop's host, because it draws pictures from addresses that no page declared. The yarn button may come, once the tool shows amount and price and orders nothing without a yes. And the line of text stays: where no host draws anything, a weaver still knows what pattern 412 looks like.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Remembering what a client declared, when each request has to speak for itself.
2. Returning a text that only announces the picture.
3. Taking a frame around a page for a promise that nothing gets out.
4. Believing that a message with the role `user` was typed by the user.
5. Removing `ui/initialize` because MCP removed `initialize`.
6. Calling a view finished after the first host has drawn it.

## Further reading

- [Extensions overview](https://modelcontextprotocol.io/extensions/overview), and the [table of clients](https://modelcontextprotocol.io/extensions/client-matrix): stages, extensions, the seven steps, and who supports what.
- [SEP-2133](https://modelcontextprotocol.io/seps/2133-extensions), *"Extensions"*, and [SEP-3392](https://modelcontextprotocol.io/seps/3392-extension-lifecycle), *"Extension Lifecycle"*, both Final.
- MCP Apps, [specification of 2026-01-26](https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/2026-01-26/apps.mdx), with the draft and the types in the same repository. The proposal behind it is [SEP-1865](https://modelcontextprotocol.io/seps/1865-mcp-apps-interactive-user-interfaces-for-mcp).
- Model Context Protocol, [*"MCP Apps - Bringing UI Capabilities To MCP Clients"*](https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/) (2026-01-26): the announcement, with a much shorter list of hosts.
- Specification, [*"Versioning and compatibility"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning), revision 2026-07-28: where an extension is declared today.
- [Roadmap](https://modelcontextprotocol.io/development/roadmap) (updated 2026-11-16), [SEP guidelines](https://modelcontextprotocol.io/community/sep-guidelines), and [SEP-2596](https://modelcontextprotocol.io/seps/2596-spec-feature-lifecycle-and-deprecation) on how features are retired: Sections 6 and 7.
- [SEP-1766](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/1766), digest-pinned tool versions (opened 2025-11-05, closed 2026-06-24), and the charter of the [Agents Interest Group](https://modelcontextprotocol.io/community/interest-groups/agents): two of the open questions.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: `mcp.server.apps`, and `advertise`, with which the scripts declare the extension.

## What to read next

This was the last post. [Post 05](mcp-005) has a skeleton for your own tool, and you can now read the [specification](https://modelcontextprotocol.io/specification/2026-07-28/basic) itself. Two posts are worth a second look:

- **[Post 23 - Project 4: One server, every client](mcp-023):** the entry for the host in which your first server will run, and the test that keeps it useful everywhere.
- **[Post 01 - What MCP is, and the problem it solves](mcp-001):** the same argument about $N$ and $M$, which reads differently after twenty-three posts.
