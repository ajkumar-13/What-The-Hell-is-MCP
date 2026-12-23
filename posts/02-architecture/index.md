# 02 - The architecture: hosts, clients, and servers

> **TL;DR.** The Model Context Protocol (MCP) has three roles: host, client, and server. The names sound familiar, and one of them is easy to misread, so that a bug report can name the wrong thing entirely. In this post we give every job to one role, and follow a tool name from the model to the one server that has to act on it. On the way, two servers offer a tool with the same name, and somebody has to decide what the model gets to see.

![One host containing three clients labelled A, B and C, each with a single arrow crossing the protocol boundary to its own server, and each server reaching a different backing system outside MCP.](diagrams/01-host-clients-servers.svg)

*One host, three clients, three servers. We keep these three servers through the whole post.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **The application on your screen is the host.** It holds the model, the conversation, and consent.
- **A client is a small object inside the host.** It looks after one connection to one server. Three servers mean three clients.
- **A server sees one request at a time.** It is not sent the conversation, and it cannot tell who thought of an argument.
- **The model picks a tool name, and the host finds the server.** It looks the name up in one merged catalogue.
- **Two tools with one name need a rule.** The host can qualify both names, let one hide the other, or refuse. Hiding is the dangerous one, because it is silent.
- **Each building block has its own starter.** The model starts tools, the application attaches resources, and the user picks prompts.
- **Consent belongs in the host, and validation in the server.** Each side knows something that the other cannot see.

**Have ten minutes?** Read [Section 3](#3-the-client-owns-one-connection-and-nothing-else) for the confusing role, [Section 6](#6-name-collisions-and-the-three-strategies) for the shared name, and [Section 8](#8-why-the-host-is-the-security-boundary) for consent.

</details>

> **Before you start.**
>
> **Prerequisites:** [Post 01 - What MCP is, and the problem it solves](mcp-001).
>
> **Safe to skip?** You can skip this post if you can say how many clients a host runs for a given configuration, what a host does when two servers both export `search`, and why consent cannot live in a server.
>
> **After reading, you will be able to:**
>
> - Assign any responsibility in an MCP setup to the host, the client, or the server, without guessing.
> - Trace a tool name the model chose back to the exact connection that will carry the call.
> - Predict what a host does when two connected servers export the same tool name.
> - Explain why consent belongs in the host while validation belongs in the server.

---

## 1. The question: who owns which job?

It is half past six in the morning on a film set, and the director wants rain. The director does not go looking for a hose. They say so at the production desk, where three radios stand in a row, each tuned to one crew: lights, sound, effects. Somebody picks up the third radio, and it rains.

An hour later there is a note on the desk: *the radio is broken*. Which radio? And is it the radio at all, or a crew that has stopped answering?

MCP has its own version of that note: *the client cannot connect to my server*. It arrives with a screenshot of a chat window, and nobody can answer it, because its author thinks that the client is the application on the screen.

It is not. The application is the **host**, the production desk with the director sitting at it. Inside the host run several **clients**, the radios, one for each server in use. The **servers** are the crews. One of the connections failed. Which one, and at which end? The report squeezes both questions into one word.

[Post 01](mcp-001) introduced the three roles in one picture. Here we give each of them its jobs, and we will be fussy about the names. That pays twice: when you debug, and when you ask who protects the user. The JSON-RPC messages between them come in [post 03](mcp-003).

## 2. The host owns the model, the conversation, and consent

The host is the application that a person uses. Claude Desktop, Claude Code, Grok Build (formerly Cursor), VS Code, and Zed are hosts, and so is the small command-line host that you build in [post 11](mcp-011).

The specification's [Architecture page](https://modelcontextprotocol.io/specification/2026-07-28/architecture) gives the host a long list of duties. It creates the clients and controls their permissions and lifecycle. It enforces security policies and consent, and handles the user's authorisation decisions. It coordinates the model and brings together the context from all clients.

For us, that list puts three things in the host:

- **The model.** It reads the tool descriptions and decides that `run_query` is the right call for "how many signups last week".
- **The conversation.** The host keeps what the user typed and what came back from every server. The specification's design principles say that servers should not be able to read the whole conversation, nor "see into" other servers.
- **Consent.** Approval windows, lists of allowed tools, "always allow for this project", and the decision to connect to a server at all.

> **Good to know.** A host does not need a model. A script that calls three tools every night by a fixed rule, and asks nobody, is an ordinary host. Nothing in a `tools/call` request mentions a model, and no field tells a server whether one is involved. The intelligence is not in the protocol, and not in the server.

## 3. The client owns one connection and nothing else

The host creates one **client** for each server that it wants to use, and each client speaks to **exactly one server**. The Architecture page calls this a 1:1 relationship. A remote server may answer many clients at once, but each of them has only that one server.

It looks after four small things:

1. **A transport.** The messages travel through the pipes of a process that the host started, or to one Hypertext Transfer Protocol (HTTP) endpoint.
2. **Request correlation.** Each response goes to the request with the same id, on this connection. Client A's request `5` has nothing to do with client B's request `5`.
3. **Metadata for each request.** The client attaches the protocol revision and its own capabilities to every single request. Section 9 says why.
4. **What that one server offers.** The client keeps the lists of tools, resources, and prompts that it last read, and handles notifications, for example that a list has changed.

A client does not choose a tool, does not know what the user typed, and cannot see another client's server. It has no judgement. So "why did the client choose that tool?" is really a question about the host.

### Counting clients

**Count the servers in the configuration that are switched on. That is the number of clients. There is still one host.**

Post 01 added one entry to a host's file. Here are three:

```json
{
  "mcpServers": {
    "files": { "command": "uvx", "args": ["..."] },
    "docs":  { "command": "uvx", "args": ["..."] },
    "db":    { "command": "uvx", "args": ["..."] }
  }
}
```

Three keys, three clients, and one host: the first figure again. To keep the block short, every entry is a local command. The docs server in the figure is remote, and its entry would hold a web address instead, in a form that differs from host to host.

Keep an eye on the keys `files`, `docs`, and `db`. Whoever set up this host chose them, and may rename them. In Section 6 these labels get a job.

> **Watch out.** Do not plan for one client that talks to two servers, or for a pool of connections that several servers share. A design that needs this is a design for a host, with two clients in it.

Post 01 warned that "MCP client" often means the whole application. The project's own [Extension Support Matrix](https://modelcontextprotocol.io/extensions/client-matrix) has a table called "Host applications", with Claude Desktop and Cursor in it, and the column that lists them is headed *Client*. In this series a client is the small object, and you write one by hand in [post 10](mcp-010).

## 4. The server is the code this series builds

The server offers tools, resources, and prompts. It is the part that you will learn to build, and it is meant to be the simplest. The first of the specification's four design principles says that servers should be extremely easy to build. The host does the complicated coordination.

A server holds what nobody else should hold: the database password, the access token for an application programming interface (API), the path of the folder that it may read. It can be a process on your laptop or a service on the other side of the internet. The protocol treats both alike, and only the transport differs ([post 04](mcp-004)).

What matters most about a server is how little it sees. A crew on the film set hears "rain, now" and has never read the script. With each request, a server receives a method name, some arguments, and metadata. It does not receive the conversation, or a list of the host's other servers.

> **Find the mistake.** A colleague plans the support for your new server: "We log every request in full. When a user complains about a wrong answer, we open our log and see what they asked the assistant, and why it chose our tool." What will be missing from that log?

<details>
<summary>Show the mistake</summary>

**Both things, as a rule.** The log holds the method, the arguments, and the metadata. The conversation and the model's reasons stay in the host. The model may copy some of the user's words into an argument, but your log does not show which words those are.

</details>

The blindness goes further. Take one argument, a file name. A person may have typed it. The model may have inferred it, or copied it from a web page. It may even come from another server's result. Inside your server, all four look the same.

This is deliberate. A server that knows nothing about its neighbours is easy to combine with them, which is the second design principle. Section 8 shows the price.

## 5. One catalogue, built from every connection

Back to our three servers. A user asks how many people signed up last week. The model has read the descriptions and settles on `run_query`, which only the db server offers.

> **Predict first.** What does the model itself now send to the db server?
>
> - **A.** Nothing at all, not even the name of the tool.
> - **B.** A `tools/call` request with the query in it.
> - **C.** The user's question, so that the server can write the query.

<details>
<summary>Check your prediction</summary>

**A.** The model has no connection to any server. It hands a name and some arguments to the host, and the right client sends the `tools/call`. The director says "rain", and somebody else holds the radio.

</details>

So how does the host know which client to use? Each client first asks its own server what it has, with `tools/list`, `resources/list`, and `prompts/list`. It may first call `server/discover`, to learn which of these the server supports. Every server must implement that method, and a client is free to skip it.

The host merges the answers into one **capability catalogue**, a flat map from a name to the connection behind it:

| Name the model sees | Client | Resolves to | Name sent on the wire |
|---|---|---|---|
| `read_file` | A | files server | `read_file` |
| `files.search` | A | files server | `search` |
| `docs.search` | B | docs server | `search` |
| `fetch_page` | B | docs server | `fetch_page` |
| `run_query` | C | db server | `run_query` |

![The host's catalogue as a table with three columns: the name offered to the model, the client, and the name sent on the wire. The model sees only the first column. Beside it, three server cards show the names that each server exposes. Two rows are tinted, because two servers both export a tool called search.](diagrams/02-capability-catalog.svg)

*Left, the host's catalogue, of which the model sees only the first column. Right, what each server offers.*

The model is offered the first column, together with each tool's description and input schema. It picks a name. The host looks it up, finds the client, removes anything that it added, and has the client send `tools/call` with the name in the last column, the only one the server knows.

For a server author, two things follow:

- **The model picks a tool, not a server.** A prefix such as `docs.` may give it a hint, but the host alone decides where the call goes.
- **Your description is in a competition.** `search_docs` stands in one list with the tools of every other connected server, and the model goes by names, descriptions, and schemas. [Post 06](mcp-006) shows how to win that fairly.

> **Tip.** A question about the documentation ended up at the files server? Do not start with the server that got the call. Look at the host's map from names to connections, and at the descriptions that the model was given.

### The list must not depend on what happened before

Suppose that a second tool, `query`, appears in your `tools/list` only after somebody has called `connect_database`. But put two copies of the server behind a load balancer, which spreads the requests over them, and `query` comes and goes, depending on which copy answers.

Revision 2026-07-28 forbids this. The [Tools page](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) says that the list must not vary per connection, or as a side effect of other requests on the connection. It may change over time, and it may depend on the credentials that come with the request. So filter by who is asking, not by what they did before. The pages on resources and prompts have the same rule.

> **Good to know.** Caching is a separate matter. A finished list, with the `resultType` `"complete"`, must carry two hints: `ttlMs` says how long it stays fresh, and `cacheScope` says who may share it. They came with SEP-2549, one of the Specification Enhancement Proposals (SEPs) that change the protocol ([post 07](mcp-007)).

## 6. Name collisions, and the three strategies

Two crews can each have a Sam. On the lights radio, "Sam" is clear, and so it is on the sound radio. At the production desk it is not.

In the same way, a tool name is only expected to be unique **inside** one server. The Tools page warns that whoever combines tools from several servers may meet collisions, with two `search` tools as its example, and should have a strategy against them, such as a prefix that identifies the server. You will meet three:

1. **Qualify.** The host offers the shared name as `<connection>.<tool>` and removes the prefix before the call. Both tools stay within reach. This is the way that the specification suggests.
2. **Shadow.** The first one wins, or the last one, usually by their order in the configuration file. The other tool disappears from the catalogue without a word. The model never sees it, so it is never called, and nothing logs an error.
3. **Refuse.** The host drops the duplicate, or does not load the second server, and says so. This is the noisiest way, and so the kindest.

> **Find the mistake.** A host developer writes: "We qualify, but only the newcomer. The files server is first in the file, so it keeps `search`, and the docs server gets `docs.search`. Both tools can be reached, so nobody loses anything." What does the docs server lose?

<details>
<summary>Show the mistake</summary>

**A fair chance of being picked.** Look at the list with the model's eyes. One tool is called `search`, and it sounds like the search for everything. The other sounds like a special case. And if somebody reorders the file, the names change.

</details>

That is why a careful host renames **both** sides, as in our table. Some hosts put a prefix on every name, shared or not. That is defensible too, and it costs the model the plain names that it may know from its training or from an earlier turn.

### Where the prefix comes from

A server also reports a name for itself, in a field called `serverInfo`, and it looks like the perfect prefix. But the Tools page says that this name "is not guaranteed to be unique across servers and **SHOULD NOT** be relied upon for disambiguation."

> **Watch out.** Two different servers may both call themselves `filesystem`. A host that builds its prefixes from that gets `filesystem.search` twice, and the collision is back. The keys from Section 3 are better: they were chosen on this machine, and each is unique in its file.

### What you can do as a server author

You cannot choose the host's strategy, and a popular server will meet all three. But you can choose the name. `search`, `query`, `get`, `run`, and `list` are likely to collide, and `search_docs` far less.

If a user says that your `search` "does nothing" and no log shows an error, ask first what else is connected. Another server's `search` may have hidden yours.

The specification also says that a name should have 1 to 128 characters: letters, digits, underscore, hyphen, and dot, all from the American Standard Code for Information Interchange (ASCII). Each of these rules is a *should*, not a *must*, so you will meet names that break them.

> **Watch out.** A slash is not on that list, so write `files.search` and not `files/search`. Otherwise the tool may be refused or renamed on its way to the model. Some model providers allow no dot either, and a host may then fall back to `files_search`.

You build and test the qualifying catalogue in [post 11](mcp-011). A server can also take a trusted tool's name *on purpose*, and that attack comes in [post 19](mcp-019).

## 7. Who controls what

Post 01 sorted tools, resources, and prompts, the three **primitives**, by who pulls the trigger. Now look at what that means for a host.

> **Predict first.** Your server offers a to-do list as a resource. The host shows resources in a picker, and that is the only way it uses them. The user does not open the picker, and asks: "What is on my to-do list?" What happens to your resource?
>
> - **A.** The model sees that it fits the question, and reads it.
> - **B.** It is not read, although it holds the answer.
> - **C.** The host sends it along with every question, to be safe.

<details>
<summary>Check your prediction</summary>

**B.** The application decides about resources. This one leaves the choice to the user, and the user did not choose. A is how tools work, so if you want that, offer a tool.

</details>

![A control matrix showing that the model starts tools, the host starts resources, and the user starts prompts, with the other parties marked as able to block, to take part, or not to choose at all, and a closing note that whoever starts an interaction the host can still refuse it.](diagrams/03-who-controls-what.svg)

*Read one row at a time. One party is meant to start it.*

**Tools are model-controlled.** The Tools page says that the model can discover and invoke them by itself, from its understanding of the context and the user's prompts. The same page adds a warning: there should always be a human in the loop who can deny a call. Applications should make clear which tools the model can see, show when one is used, and ask for confirmation.

**Resources are application-driven.** According to the [Resources page](https://modelcontextprotocol.io/specification/2026-07-28/server/resources), the host decides how to use them. It may offer a list to pick from, let the user search and filter, or attach something automatically, by a rule of its own or by the model's selection. The model has a say only if the host gives it one.

**Prompts are user-controlled.** The user selects them, typically as a slash command or from a menu. The word is about *when* a prompt is used, and not about who wrote it. The text comes from the server.

> **Tip.** Ask who should make the decision. If the model should get something on its own, build a tool, even if it feels like data. If the application should place something in the context, build a resource. If a person should start the work with one click, build a prompt. [Post 07](mcp-007) works through the borderline cases.

Two limits. All three pages add that the protocol does not mandate any specific user interaction model, so the words describe a purpose and not a screen that every host must build. And they say who may *start* something, not who may *stop* it. The host can refuse all three.

## 8. Why the host is the security boundary

Now put Sections 2 and 4 side by side. The host can see the user, the conversation, every connected server, and what the model wants to do next. A server sees one request. That is by design: the host controls what passes between servers, and it enforces the security boundaries.

So these questions belong in the host:

- Should this server be offered to the model at all, in this conversation?
- Did this argument come from the user, or from a text that arrived from somewhere else?
- Should a person see this call before it runs?
- May the output of this server's tool become the input of that server's tool?

A server lacks the facts for every one of them. It can ask for a confirmation, as [post 08](mcp-008) shows, but even that question travels through the client, and the host decides who gets to see it.

This does not let the server off the hook. It moves it to a different one:

| | Host | Server |
|---|---|---|
| Its half | consent and isolation | authorisation and validation |
| What it knows | whether the person agreed, and what each server sent back | which rows this token may read, which paths are allowed, which arguments are nonsense |
| What it cannot see | the rules of the system behind the server | the user, the conversation, the other servers |

The Tools page makes the server's half a *must*: servers must validate all tool inputs and implement proper access controls. Neither half replaces the other. A setup with only one of them looks fine until the day it matters.

> **Watch out.** Do not rely on the host's approval window to protect your server. The Tools page makes the human in the loop a **SHOULD**. The specification's [overview](https://modelcontextprotocol.io/specification/2026-07-28) says that hosts "must obtain explicit user consent before invoking any tool", and adds that the protocol cannot enforce this. A request does not say whether anybody was asked. Give your server its own checks, and credentials that allow as little as possible.

The host has a weak spot of its own. Tool descriptions and annotations, the small hints such as "this tool only reads", are written by the servers. The Tools page says that clients *must* treat annotations as untrusted unless they come from a trusted server, and the protocol's blog explains why (see Further reading). A guard who has to believe what the visitors say about themselves can be fooled, and [post 19](mcp-019) shows how.

## 9. What this picture no longer contains

If you learned MCP before revision 2026-07-28, you will miss the setup phase, in which client and server introduced themselves. SEP-2575 took out the `initialize` handshake, and SEP-2567 took out sessions and the `Mcp-Session-Id` header. The word `initialize` no longer appears anywhere in the schema.

Instead, the client puts the introduction into the `_meta` field of **every single request**. Two keys are required there, `io.modelcontextprotocol/protocolVersion` and `io.modelcontextprotocol/clientCapabilities`. The server must not rely on earlier requests over the same connection to fill in the context. A client that wants to know more in advance sends one ordinary request, `server/discover`.

> **Watch out.** A diagram or a tutorial with an `initialize` step describes an older revision. Its three roles are still right. Its setup phase is not.

So the client got thinner. It used to guard a state that both sides had agreed on for this connection. Now what matters travels in each message, and a server can be an ordinary web service, with a load balancer handing each request to whichever copy comes next.

And if something has to survive between two calls, such as the open database from Section 5? Then the server returns a **handle**, an identifier that it made up, and gets it back as an ordinary argument of the next call. The three roles have not changed, only how much the one in the middle has to remember. [Post 03](mcp-003) shows the messages.

## Case file: the hut that nobody could book

Now use the roles. This office is invented. It takes bookings for mountain huts, its staff work with an assistant, and you look after the setup. For a year the host has had one server, `huts`, which you wrote. It offers `search`, which finds free beds, and `book_bed`, which reserves one and charges a deposit. On Monday a colleague added a second server at the end of the file: `trails`, a remote service run by somebody else. It offers `search` too, for reports on the paths.

Since Monday, whoever asks for a free bed on Friday gets a report about snow on the path. The log of `huts` has not shown a single `search` since then, although `book_bed` still works. No error appeared.

> **Case question 1.** Where do you look first?
>
> - **A.** In the `huts` server, because its `search` has stopped working.
> - **B.** In the list of tools that the host offers to the model.
> - **C.** In the model's reasoning, because it prefers the wrong tool.

<details>
<summary>Check your answer</summary>

**B.** A silent change on the day a second `search` arrived looks like a host that shadows, and here the last one wins. If so, the list holds one `search`, and it belongs to `trails`. A does not fit: `book_bed` works, so the server is running, and a broken `search` would still show up as calls in its log. C is possible only if both tools are in the list, so look there first.

</details>

> **Case question 2.** The list does hold a single `search`, from `trails`. You cannot change the host or the other server. What do you repair?
>
> - **A.** You rename your tool to `search_free_beds`.
> - **B.** You move `huts` to the end of the file, so that yours wins.
> - **C.** You give your server a unique name in its `serverInfo`.

<details>
<summary>Check your answer</summary>

**A.** Two different names do not collide, whatever the host's strategy is, and the new name tells the model what the tool is for. B turns the fault around: now the reports on the paths disappear, just as silently. C changes a name that no host should build on.

</details>

> **Case question 3.** The office finds the approval windows tiring. A colleague proposes to switch them off for `book_bed`: "Our server checks that the hut exists, that the bed is free, and that the card is valid. What could go wrong?" What do you answer?
>
> - **A.** Agreed. The server validates every argument, and that is what validation is for.
> - **B.** Agreed, if the server refuses calls whose arguments the user did not type.
> - **C.** Keep them. The server can check that a booking is possible, and not that somebody wanted it.

<details>
<summary>Check your answer</summary>

**C.** A sentence in one of the remote reports could lead the model to book a bed. Such a call has a real hut, a free bed, and a valid card, so it passes every check. B needs something that the server cannot tell. If there are too many windows, begin with your own `search_free_beds`, which only reads.

</details>

<details>
<summary>Close the case</summary>

Rename the tool, and check that both searches now stand in the list. Keep the approval on `book_bed` and the checks in the server, because they answer different questions. Then ask the makers of the host to report such a collision next time.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Saying "client" and meaning the application, so that nobody knows which connection failed.
2. Calling a tool `search`, and finding out later that another server's `search` has hidden it.
3. Building the prefix from the name that a server reports for itself, or joining it with a slash.
4. Offering a resource for something that the model should fetch on its own.
5. Counting the host's approval window as the server's own protection.

## Further reading

- Specification, [*"Architecture"*](https://modelcontextprotocol.io/specification/2026-07-28/architecture), revision 2026-07-28: the duties of each role, and the four design principles.
- Specification, [*"Tools"*](https://modelcontextprotocol.io/specification/2026-07-28/server/tools), [*"Resources"*](https://modelcontextprotocol.io/specification/2026-07-28/server/resources), and [*"Prompts"*](https://modelcontextprotocol.io/specification/2026-07-28/server/prompts), revision 2026-07-28: each says who controls what in its section "User Interaction Model", and each states the rule for lists. The Tools page also has the rules for names.
- SEP-2575, [*"Make MCP Stateless"*](https://modelcontextprotocol.io/seps/2575-stateless-mcp), and SEP-2567, [*"Sessionless MCP via Explicit State Handles"*](https://modelcontextprotocol.io/seps/2567-sessionless-mcp) (2026): what Section 9 says is gone, and why.
- Hungerford, O., Morrow, S., and Chang, L., [*"Tool Annotations as Risk Vocabulary: What Hints Can and Can't Do"*](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/) (2026): why a host must not trust the hints of an untrusted server.
- Model Context Protocol, [*"Extension Support Matrix"*](https://modelcontextprotocol.io/extensions/client-matrix): the table from Section 3 that lists hosts under the heading "Client".

## What to read next

- **[Post 03 - The wire protocol: JSON-RPC, discovery, and the stateless model](mcp-003):** the same three roles, with every message and every `_meta` key written out.
- **[Post 11 - Building a host: the tool loop, many servers, and permissions](mcp-011):** this host in code, with the catalogue of Section 6 and the approval of Section 8.
