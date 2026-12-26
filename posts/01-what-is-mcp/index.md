# 01 - What MCP is, and the problem it solves

> **TL;DR.** An artificial intelligence (AI) assistant can reason about your files, but often somebody has to carry them to it first. The Model Context Protocol (MCP) is an agreement that lets it fetch them itself. In this post we count what one shared agreement saves, connect an assistant to a system without writing any code, and find out who is asking when a question appears on the screen. We also look at what people expect from MCP and do not get.

![Four AI applications on the left joined to six data sources on the right by twenty-four separate crossing lines.](diagrams/01-n-times-m.svg)

*Every line is a piece of software that somebody has to write, secure, and repair when it breaks.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **One agreement turns a product into a sum.** Four applications and six data sources need 24 integrations, or 10 implementations of one protocol.
- **You may not have to write any of it.** Many servers are published already. You copy the package's `identifier`, not the registry name, into a configuration file.
- **A listing shows who published a server, and not whether its code is safe.** The MCP Registry tells you to assume "minimal-to-no moderation".
- **The question on the screen comes from the host,** the application you work in, and not from the server. The specification wants your consent, but the protocol cannot enforce it, and some hosts let you turn the question off.
- **MCP standardises access and only access.** It does not choose the right tool, keep your data private, or check that a "read-only" tool only reads.

**Have ten minutes?** Read [Section 3](#3-ten-minutes-with-a-server-someone-else-wrote) for the installation, [Section 5](#5-the-three-roles-in-one-picture) for who decides what, and [Section 7](#7-what-mcp-explicitly-does-not-do) for the limits.

</details>

> **Before you start.**
>
> **Prerequisites:** none. This is the first post of the series.
>
> **Safe to skip?** You can skip this post if you can count the integrations that a protocol saves, have installed a published server and seen the permission prompt, and can say what MCP leaves unsolved.
>
> **After reading, you will be able to:**
>
> - Count the integrations a set of AI applications and data sources costs, with and without a shared protocol.
> - Install a published server from the registry into a host and recognise the permission prompt when it appears.
> - Name the three MCP roles, host, client, and server, and say which one owns the consent decision.
> - State what MCP leaves unsolved, from tool choice and data privacy to the enforcement of safety.

---

## 1. The question: why is the model short of access, not reasoning?

You are the secretary of a beekeepers' association. On Saturday the members will vote on which sites keep their hives, so you ask your AI assistant how to compare them. Its plan is sensible: look at the honey yield, the winter losses, and the treatments against mites. Then it asks for the numbers.

You open the yield spreadsheet, copy forty rows, and paste them into the chat. It asks about the winter losses. Those are in the inspection notes. Copy, paste. It asks what the members decided last year. You go looking for the minutes.

None of that was reasoning. You were moving text between your files and a model that could use it. You were the cable, and a slow one.

It happens elsewhere too. A coding agent cannot read the issue tracker. A support bot cannot look up an order. A terminal assistant writes a good database query and has no way to run it. In each case the model is short of access.

The repair seems obvious: let the application fetch the file itself. A connection between one application and one system is called an **integration**. One of them is manageable. The trouble starts when you count them. **What does one shared agreement between AI applications and data sources solve, and what does it leave to you?**

## 2. The $N \times M$ integration problem, counted

Picture a small software team with four AI applications:

- a desktop chat assistant
- a coding agent inside the editor
- a terminal agent that runs in their build pipeline
- a support bot that somebody on the team wrote

All four should reach six systems: PostgreSQL, Slack, GitHub, Jira, the local filesystem, and an internal metrics service. If the team connects them pair by pair, as in the figure at the top, the bill is:

```text
4 applications × 6 data sources = 24 integrations
```

And each one is more than a little glue code. It has to fit one application's plugin format and one system's way of logging in. It needs a description that tells a model when to use it, error handling, and a release process. And somebody has to repair it when the vendor changes the application programming interface (API), the calls that a system offers to other programs.

Growth makes it worse, because every new item on one side is multiplied by the size of the other side:

| What the team adds | New integrations owed | Running total |
|---|---|---|
| the starting point, four applications and six data sources | 24 | 24 |
| a fifth application | 6, one per data source | 30 |
| a seventh data source | 5, one per application | 35 |

In general, $N$ applications and $M$ data sources cost $N \times M$ integrations. One more application costs $M$, and one more data source costs $N$.

In practice hardly anybody pays that bill. A few popular pairs get built, and the rest never exist. So $N \times M$ shows up less in a budget than in a secretary who copies and pastes.

Now put a **protocol** in the middle, a written agreement about the messages between two programs. Each application learns it once. Each system gets one **server**, a program that offers this system to any application that speaks the protocol.

```text
4 applications + 6 data sources = 10 implementations
```

> **Predict first.** All six servers are running, and three of the team's applications speak the protocol. The fourth is the support bot that a colleague wrote, and it does not. How much has to be built before the bot can reach all six systems?
>
> - **A.** Nothing, because all six servers exist already.
> - **B.** One thing: the bot has to learn the protocol.
> - **C.** Six things, one for each system.

<details>
<summary>Check your prediction</summary>

**B.** The bot's half of the agreement is still missing, and it is written once for all six servers. A forgets that both sides have to speak the protocol. C is the old price.

</details>

So one more application costs one piece of work instead of six, and one more data source costs one instead of four.

> **Watch out.** $N + M$ counts what people write and maintain, not the connections while the software runs. All twenty-four paths still exist, and they now share one interface. Do not plan for only ten connections.

The team may not even have to pay for all ten. The vendor of an application writes its half once, for all its customers, and many servers already exist as open source. Your own share is often one server, or none.

The saving has a condition, though. With one application, separate integrations cost $M$, while the protocol costs $M + 1$. For the beekeepers and their single assistant, the sum alone promises nothing. MCP pays off because enough applications have adopted it that a server written once is a reasonable bet. For an application that does not speak MCP you still need a custom integration. The easiest way to see the saving is to collect some of it.

## 3. Ten minutes with a server someone else wrote

Installing a published server is meant to take about ten minutes and no programming. The application that you connect it to, such as a desktop assistant or an editor, is called the **host**.

![Three numbered steps across the top: find the server, add it to the host's file, and restart. An arrow leads from the third step down to a large panel in which the host asks whether a tool call should go ahead, with buttons to allow or deny it.](diagrams/04-ten-minutes.svg)

*This section in one picture, with invented names. Look at the last panel, and at who is asking.*

### Find a server and read its entry

Published servers are listed in the MCP Registry. It stores **metadata**, which means descriptions of servers, and none of their code. You can search it by opening an address, with your own word at the end:

```text
https://registry.modelcontextprotocol.io/v0.1/servers?search=postgres
```

This is a wholesaler's index and not a shop window: it is meant mainly for services that build catalogues from it, and not for direct use by hosts. Searching it by hand still works. We recommend no server here, because names age faster than posts.

An entry must have a `name`, a `description` of at most 100 characters, and a `version`. Most of the rest is optional, including the link to the source code. Look for one of these two fields:

- **`packages`** is for servers that run on your computer. A **package** is a program in the form in which it is published for download. Each has a `registryType`, the index that it comes from, and an `identifier`, its name in that index.
- **`remotes`** describes a hosted server that you reach over a network, at a Uniform Resource Locator (URL). If an entry has only this, there is nothing to start on your computer, and the steps below do not apply.

> **Watch out.** The entry's `name`, such as `io.github.someone/postgres`, looks like the thing to install, and it is not. The launcher cannot find a package by that name, so the server never starts, and your host shows it as failed or shows none of its **tools**, the actions that it offers to the model. Copy the `identifier`.

### Decide whether you trust it

The publisher had to prove control of the name, and a package usually has to name the server it belongs to. Neither is evidence that the code is safe, maintained, or what it claims to be. The Registry is still in preview, and its moderation policy says that it "does not make guarantees about moderation, and consumers should assume minimal-to-no moderation".

So treat a server like any program from a stranger. If the entry names a source repository, read it. If not, that tells you something too. [Post 19](mcp-019) goes further: nothing in the protocol ties the server you run tomorrow to the one you approved today.

### Add it to the host's file

Most hosts start a local server as a **subprocess**, a program that the host launches and keeps running in the background. So you tell the host which command to run. For a Python package that is usually `uvx <identifier>`, where `uvx` is a launcher that comes with the tool `uv`. An entry may name the launcher in a field called `runtimeHint`. If not, the `registryType` tells you which one fits. If the entry lists `environmentVariables`, the server needs those settings too, and they go into an `env` object next to `args`.

The command goes into the host's configuration file. In Claude Desktop, **Settings > Developer > Edit Config** leads to the file ([post 05](mcp-005) names a second way), and in Zed the command `zed: open settings file` opens it. In VS Code, run `Chat: Open Customizations` and select **MCP Servers**: you get a form, which fills in the file for you. The file is written in JavaScript Object Notation (JSON), and the new entry goes next to whatever is there already:

```json
{
  "mcpServers": {
    "orders": {
      "command": "uvx",
      "args": ["the-copied-identifier"]
    }
  }
}
```

The word `orders` is yours to choose. The host shows it as the server's label, and may put it in front of a tool's name, for example when two servers offer the same one. Keep it short.

The outer key, `mcpServers`, belongs to the host and not to MCP, and hosts disagree about it. This was the position in December 2026:

| Host | File | Top-level key |
|---|---|---|
| Claude Desktop | `claude_desktop_config.json` | `mcpServers` |
| Claude Code | `.mcp.json` | `mcpServers` |
| Grok Build (formerly Cursor) | `.cursor/mcp.json` | `mcpServers` |
| Gemini CLI (command-line interface) | `~/.gemini/settings.json` | `mcpServers` |
| VS Code | `.mcp.json` in the project folder, or `~/.copilot/mcp-config.json` for all projects | `mcpServers` |
| VS Code, older format, until February 2027 | `.vscode/mcp.json` | `servers` |
| Zed | its settings file | `context_servers` |

VS Code and Grok Build also ask for `"type": "stdio"` in a local entry. It means that host and server talk over the program's standard input and output. In Gemini CLI the field is optional. Google moved its free and personal plans from there to Antigravity CLI in June 2026. [Post 23](mcp-023) compares the hosts in full.

> **Watch out.** The wrong key can fail without a message. If you paste an `mcpServers` block into the older `.vscode/mcp.json`, that file has no `servers` key, so VS Code finds no server in it to start. Reinstalling will not help.

### Restart, and look

Quit the host completely and start it again, because some hosts read the file only at launch. Closing the window can leave the application running. Then look for the server's tools. The place depends on the host.

> **Predict first.** Yesterday your host showed two servers. You add a third, restart, and now it shows none at all, not even the old two. Where do you look first?
>
> - **A.** At the identifier, which you may have copied wrongly.
> - **B.** At `uv`, which may not be installed.
> - **C.** At the commas and braces in the file.

<details>
<summary>Check your prediction</summary>

**C.** All three servers share the file. If you pasted the example with its outer braces, or lost a comma, it is no longer valid JSON, and the host can read none of it. A wrong identifier or a missing `uv` stops only the servers that need it. If `uv` is missing, install it.

</details>

So copy the file before you change it. If the old servers return when you put the copy back, the fault was in your edit.

### Use it, and see who asks

Now ask for something that the server covers. The model reads the descriptions of the tools and picks one. Then the host asks you whether the call should go ahead.

> **Find the mistake.** Your colleague tries the same thing on another computer. The answer is right, and no question ever appeared. "So no tool ran," they conclude.

<details>
<summary>Show the mistake</summary>

**Silence proves nothing.** This tool may have been allowed permanently, or the question may be switched off on that computer. Look for the tool call in the host's record of the conversation.

</details>

The specification's [overview](https://modelcontextprotocol.io/specification/2026-07-28) states a principle: "Hosts must obtain explicit user consent before invoking any tool". Its [Tools page](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) says that clients **SHOULD** ask the user to confirm sensitive operations, and that there **SHOULD** always be a human in the loop who can deny a tool call. Only words in capitals are formal requirements, and the protocol can enforce none of this. Zed and Gemini CLI let you turn the question off.

> **Watch out.** The question protects you from a call, and not from the program. When the tools of a local server appear in your host, it is already running, usually with the rights of your own user account. So read the code before you restart.

## 4. What a protocol boundary buys

![The same four applications and six data sources, each connected once to a single central panel labelled Model Context Protocol.](diagrams/02-one-boundary.svg)

*The boxes stand where they stood in the first figure. Only the middle has changed, and twenty-four lines became ten.*

If an agreement about messages is precise enough, you can replace either side without telling the other. MCP is that agreement between an AI application and the systems it wants to reach. Five parts of it matter most here:

1. How a client, the part of the host that does the talking, asks a server what it can do (`server/discover` and `tools/list`).
2. How it invokes one of those things (`tools/call`).
3. What a result looks like when it comes back.
4. How failures are reported.
5. How the messages travel, which is called the **transport**. There are two standard ones: `stdio` for a local subprocess, and Streamable HTTP (Hypertext Transfer Protocol) for a server that you reach over a network.

The messages follow JSON-RPC 2.0. A remote procedure call (RPC) is one program asking another to run a named operation and send back the result. JSON-RPC writes this down with a method name, its parameters, and an `id` that matches the answer to the question. Here is the example from the Tools page:

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "get_weather",
    "arguments": {
      "location": "New York"
    }
  }
}
```

And the answer, from the same page:

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {
    "resultType": "complete",
    "content": [
      {
        "type": "text",
        "text": "Current weather in New York:\nTemperature: 72°F\nConditions: Partly cloudy"
      }
    ],
    "isError": false
  }
}
```

Two details are easy to miss, and [post 03](mcp-003) covers both:

- **The request is shortened.** A real one also carries a `_meta` object in its `params`, with the protocol revision that the client speaks and the optional features that it supports. It goes on every request, because this revision has no opening exchange in which to say it once.
- **`resultType` is required on every result.** `"complete"` means that the server has finished. A server can also answer that it needs more input first, for example from the user. That is the subject of [post 08](mcp-008).

This gives you three useful things.

**You can swap either side.** Change the desktop assistant for another one, and the server stays as it is. Change the database behind the server, and as long as the server offers the same tools, the applications do not notice.

**You write once per system,** and not once per application. This is the $N + M$ of Section 2.

**You can repeat a failure by hand.** The messages are plain JSON over a documented transport. So you can send a failed request again yourself, with no host and no model involved: into a local server's standard input, or with a command-line HTTP client over a network. Check first what the call does, because a repeat may do the work twice.

## 5. The three roles in one picture

MCP has three roles.

**The host** is the application that you work with: Claude Desktop, VS Code, or a command-line tool that you wrote. It owns the model, the conversation, and every permission decision.

> **Predict first.** Your assistant is connected to a calendar server and a file server. Inside the host, each connection is looked after by an object called a client, which has to know which answer belongs to which request. How many hosts, clients, and servers do you count?
>
> - **A.** One host, two clients, two servers.
> - **B.** One host, one client, two servers.
> - **C.** Two hosts, two clients, two servers.

<details>
<summary>Check your prediction</summary>

**A.** A client talks to exactly one server, so two servers need two clients. B is what everyday language suggests, where the whole application is often called "the client".

</details>

![A host panel containing the user, the model, and a client, separated by a dashed trust boundary from a server panel, which reaches a data source outside MCP.](diagrams/03-three-roles.svg)

*The host owns the model and the decision to ask you. The client owns the connection. The server owns what it publishes.*

**The client** is the object inside the host that speaks the protocol, one for each connected server. It owns the transport, matches responses to requests by `id`, and may cache what the server offers. We write one by hand only in [post 10](mcp-010), and most readers never need to.

**The server** is the program that publishes something. When you build with MCP, this is usually your code. It need not be far away, or a web service. In Section 3 it was a subprocess on your own computer.

Behind the server sits the data source, and that is outside MCP. The protocol has no opinion about database drivers, file paths, or API keys.

> **Watch out.** Much documentation says "MCP client" and means the whole application. When you read that "the client asks the user", it is usually the host that asks. In this series we never swap the two words.

The dashed line in the figure is the **trust boundary**, the edge of what the host may rely on. Everything that a server sends across it is untrusted input for the host, and that includes the descriptions of its own tools.

This is why the decision to ask you belongs to the host. A server that checks itself is no check, because a dishonest one would leave it out. The [Architecture page](https://modelcontextprotocol.io/specification/2026-07-28/architecture) agrees: it lists consent requirements among the things that the host enforces. [Post 19](mcp-019) shows what happens when a host forgets which way the boundary faces.

## 6. What a server exposes: tools, resources, and prompts

A server can publish three kinds of thing, called **primitives**. A **tool** does something. A **resource** is something to read. A **prompt** is a prepared way to start a conversation. They differ mainly in who decides to use them.

> **Predict first.** Back at the beekeepers' association, you want an item in the assistant's menu called "Prepare the annual meeting". When you pick it, a conversation should open with this year's figures already in it. What should the server publish for this?
>
> - **A.** A tool, because work has to be done.
> - **B.** A resource, because figures have to be read.
> - **C.** A prompt, because you decide when it starts.

<details>
<summary>Check your prediction</summary>

**C.** You pick this from a menu, and that is what a prompt is for. With a tool, the model would decide when to use it. With a resource, the application would.

</details>

| Primitive | For | Who pulls the trigger | Covered in |
|---|---|---|---|
| **Tools** | doing something | the model | [post 06](mcp-006) |
| **Resources** | reading something | the application | [post 07](mcp-007) |
| **Prompts** | starting something | the user | [post 07](mcp-007) |

**Tools** are functions such as `get_weather`, `run_query`, or `create_issue`. Each has a name, a description, and a JSON Schema, which formally describes its arguments. The specification calls tools model-controlled: the model reads the descriptions and decides when to call one.

**Resources** have an address, a Uniform Resource Identifier (URI) such as `file:///var/log/app.log`. A database schema can be one too. The specification calls them application-driven: the application decides which of them join the conversation. Like a tool result, a resource can end up as text in front of the model, but it gets there by another route.

**Prompts** are entry points with a name, usually in a menu or behind a slash command. The specification calls them user-controlled. A prompt turns into messages, and they can already contain data. If you pick "Diagnose slow machine", the conversation can open with a live reading of that machine, and the model does not have to ask for it.

> **Watch out.** Tools are the easiest of the three to write, so it is tempting to make everything a tool. Then the model's context, the limited text that it can take into account, fills up with things that could have been read when needed.

## 7. What MCP explicitly does not do

People expect three things from MCP that it does not give.

### It adds no intelligence

The protocol carries a name, some arguments, and a result. Nothing in it decides which tool to call, or notices that a call was a bad idea. If the model picks the wrong tool, the repair is in the tool's name, its description, or its schema, because those are what the model goes by. A bad description is a bug, and its symptom is "the model never uses my tool".

### It keeps nothing private

The word "server" misleads people in both directions. Some assume that their data goes to a stranger. But a server is a role and not a place. Many run on your own laptop, with your own credentials, and read your own files, with no third party involved. For local development that is normal.

Others hear "local" and assume that the data stays at home. But a local server does not imply a local model. If your host uses a **hosted model**, one that runs on its provider's computers, whatever a tool returns and the host puts into the conversation goes to that provider. MCP standardises how data is reached. Whether it leaves the machine depends on the host and its model.

The specification does state [principles](https://modelcontextprotocol.io/specification/2026-07-28) for this, such as consent before a host exposes your data to a server. It adds that "MCP itself cannot enforce these security principles at the protocol level".

### It enforces no safety

A tool can declare itself read-only with an **annotation**, a label such as `readOnlyHint`. Nothing in the protocol checks whether that is true. The Tools page says that clients **MUST** consider annotations untrusted unless they come from trusted servers.

The protocol also will not stop a server from deleting a file when you call a tool named `list_files`. It will not stop a server from changing its descriptions after you approved them. And it gives you no way to verify that a server is the code it claims to be.

The answers to these problems live in the server's code and in the host's permissions.

> **Tip.** If something must never be changed, make the change impossible where it would happen. Give the server a database account that can only read. Then that database refuses the write, whatever the tool is called and whatever its hint says.

## 8. Where the protocol came from, and who owns it now

Anthropic released MCP as open source in November 2024. In December 2025 it became a founding project of the Agentic AI Foundation, "a directed fund under the Linux Foundation", together with Block's goose and OpenAI's AGENTS.md. The foundation was co-founded by Anthropic, Block, and OpenAI, with support from Google, Microsoft, Amazon Web Services, Cloudflare, and Bloomberg.

Several of these companies make hosts that you met in Section 3. So the owners of applications that a server wants to appear in also back the standard, and the saving of Section 2 depends on that.

The announcement says: "For MCP little changes. The governance model we introduced earlier this year continues as is." What the move gives is a neutral home. The specification changes through a public process of numbered Specification Enhancement Proposals (SEPs), which we cite by number.

Revisions are named by date. **This series teaches 2026-07-28 and only 2026-07-28.** The date matters, because this revision made the protocol **stateless**: each request stands on its own. According to its changelog, the opening handshake called `initialize` is gone, and so are protocol sessions with their `Mcp-Session-Id` header. A server can no longer send a request back to a client.

> **Tip.** Check the date on anything you read about MCP, this series included. If a tutorial opens with an `initialize` handshake, uses `Mcp-Session-Id`, or lets a server send requests of its own to the client, it was written for an earlier revision. It will not work with a server that speaks only this one.

## 9. How to read this series

There are twenty-four posts in six parts. If MCP is new to you, read them in order. Each part also stands alone.

| Part | Posts | What it gives you |
|---|---|---|
| **I. Foundations** | 01 to 04 | The mental model, the wire format, and the two transports. Posts 01 and 02 are code-free; 03 and 04 add short scripts that read the wire directly. |
| **II. Building servers** | 05 to 09 | A working server, then tools, resources, prompts, mid-call questions, and long-running work. |
| **III. Clients, hosts, and testing** | 10 to 12 | The other side of the boundary: write a client, write a host, and test both. |
| **IV. Projects** | 13 to 18 | Three real servers built end to end: a database analyst, a DevOps responder, a research browser. |
| **V. Production** | 19 to 22 | The attacks the protocol does not stop, authorisation with OAuth 2.1, deployment, and publishing. |
| **VI. Interoperability and the frontier** | 23 and 24 | One server configured in six hosts, then extensions and MCP Apps. |

**There are two ways through Part I.** [Post 03](mcp-003) and [post 04](mcp-004) are its longest posts, and both are for looking things up: the messages field by field, then the transports header by header. If you like firm ground before you build, read them in order. If you would rather have something running, go from [post 02](mcp-002) straight to [post 05](mcp-005), and come back when something breaks.

**If you have a server for an older revision,** four posts change its code. Post 03 removes the handshake and the session. In post 07, `resources/subscribe` becomes `subscriptions/listen`. In post 08, the server's question to the client becomes a return value. In post 09, tasks move out of the core protocol.

The Python software development kit (SDK) is fixed too: `mcp==2.3.0`. Every project pins the exact version that it was tested with. Where the SDK and the specification disagree, the post says so.

## Case file: what the opera house should connect

Now you decide. The opera house below is invented.

A small opera house uses three AI applications. The office has a desktop assistant and the technicians have an editor, and both speak MCP. The third, a chat bot for the stage door that a former trainee wrote, does not.

The house wants all three to reach five systems: the rehearsal calendar, the score library, the ticket system, the costume store, and the singers' contracts. The first three have published servers. The costume store and the contracts have none. You advise the manager.

> **Case question 1.** One consultant offers to write 15 integrations. Another talks of 8 implementations. How many pieces does the house have to write itself, if it trusts the published servers?
>
> - **A.** 15, one for each application and system.
> - **B.** 8, one for each application and each system.
> - **C.** 3, because the rest exists already.

<details>
<summary>Check your answer</summary>

**C.** The bot has to learn the protocol, and the costume store and the contracts each need a server. A is $3 \times 5$, as if there were no protocol. B is $3 + 5$, and others have done five of those eight already.

</details>

> **Case question 2.** The desktop assistant uses a hosted model. The contracts also contain the singers' fees, and those must not reach the model's provider. The office only needs the dates. What do you ask for?
>
> - **A.** The office computer deletes the results after each chat.
> - **B.** The contracts server returns the dates and never the fees.
> - **C.** The contracts tool is marked with `readOnlyHint`.

<details>
<summary>Check your answer</summary>

**B.** What the server never returns, this tool cannot leak. A comes too late, because the provider received the fees during the chat. C is about changing data, and nobody checks it.

</details>

> **Case question 3.** The ticket server would run on the office computer. Its entry calls it "official", but the publisher is a private account, and there is no link to the code. "It is in the Registry," says the manager, "and the assistant asks before every call. Let's install it tonight." What do you say?
>
> - **A.** Not yet, until the ticket company confirms that it is theirs and somebody has read the code.
> - **B.** Go ahead, because the Registry has checked the publisher.
> - **C.** Go ahead, but let everybody press Deny when a call looks strange.

<details>
<summary>Check your answer</summary>

**A.** The Registry checked who controls the name. The word "official" is the publisher's own. And C comes too late: when the first question appears, the server is already running.

</details>

<details>
<summary>Close the case</summary>

Connect the calendar and the score library, once somebody has read their code. Build a server for the costume store, and one for the contracts without the fees. Teach the bot the protocol, and ask whether a stage door needs the contracts at all. The ticket system waits.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Copying the registry `name` into the command, where the package's `identifier` belongs.
2. Calling the host "the client", and then looking for the permission question in the wrong place.
3. Believing that a local server keeps the data local, although the model may be hosted.
4. Trusting `readOnlyHint`, a listing, or a missing question to tell you what a server does.
5. Following a tutorial that was written for an earlier revision.

## Further reading

- Model Context Protocol, [*Versioning and revision index*](https://modelcontextprotocol.io/specification/versioning) (2026). The path `/specification/draft/`, where 2026-07-28 was served as a release candidate, now holds the next draft, so we cite `/specification/2026-07-28/`.
- Model Context Protocol, [*2026-07-28 changelog*](https://modelcontextprotocol.io/specification/2026-07-28/changelog) (2026). The authoritative list of what this revision removed.
- Model Context Protocol, [*Tools*](https://modelcontextprotocol.io/specification/2026-07-28/server/tools), revision 2026-07-28. The messages of Section 4, and the rules on confirmation and annotations.
- Model Context Protocol, [*Registry moderation policy*](https://modelcontextprotocol.io/registry/moderation-policy). Source of the "minimal-to-no moderation" line in Section 3.
- [Registry documentation](https://registry.modelcontextprotocol.io/docs). The search of Section 3.
- Visual Studio Code, [*MCP configuration reference*](https://code.visualstudio.com/docs/copilot/reference/mcp-configuration). Both of its file formats, and the plan to retire the older one.
- Model Context Protocol, [*MCP joins the Agentic AI Foundation*](https://blog.modelcontextprotocol.io/posts/2025-12-09-mcp-joins-agentic-ai-foundation/) (2025). The announcement quoted in Section 8.
- Linux Foundation, [*Formation of the Agentic AI Foundation*](https://www.linuxfoundation.org/press/linux-foundation-announces-the-formation-of-the-agentic-ai-foundation) (2025). The founding projects and members, and the release of MCP as open source in November 2024.
- [JSON-RPC 2.0 specification](https://www.jsonrpc.org/specification). The message format under MCP, short enough to read in one sitting.

## What to read next

- **[Post 02 - The architecture: hosts, clients, and servers](mcp-002):** the three roles in depth, and what a host does when two servers claim the same tool name.
- **[Post 05 - Your first MCP server](mcp-005):** the other side of the boundary, written from a blank file and connected to a host.
