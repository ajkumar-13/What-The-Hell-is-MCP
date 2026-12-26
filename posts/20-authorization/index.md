# 20 - Authorization: OAuth 2.1 for MCP servers

> **TL;DR.** As soon as several people can reach a Model Context Protocol (MCP) server over HTTP, it has to decide whom to serve. MCP leaves the login to an existing standard, OAuth 2.1 ("Open Authorization"), so your server only has to check a token that somebody else issued. In this post we follow one request from its first refusal to its answer, and build those checks. What may surprise you is how much a perfectly genuine token leaves open.

![A sequence diagram with three lifelines: the MCP client in the host, your MCP server as the resource server, and the authorisation server. Numbered exchanges run down the page: a POST without a token, a 401 with a WWW-Authenticate challenge, and a fetch of the protected resource metadata. Then come three exchanges between the client and the authorisation server alone: its metadata, a login request with PKCE and a resource parameter that returns a code and an issuer, and a token request. Last, the same POST is repeated with a bearer token and answered with 200. A band at the foot says that the resource server publishes the metadata, answers 401 with a challenge, checks the token on every request, and issues no tokens.](diagrams/01-three-party-flow.svg)

*Your server takes part in four of the seven exchanges, and it issues nothing.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **A local stdio server needs none of this.** It takes its credentials from the environment.
- **Your server only checks tokens.** It refuses with a pointer to one small document, and the client finds the rest of the way.
- **A valid signature is not enough.** The token must also be issued for *your* server, and the SDK does not read that claim for you.
- **`401` means "get a token". `403` means "this one does not cover it".**
- **A good token does not say which records its user may touch.** That is your own code. Checked locally, it also outlives a locked account.
- **Clients compare issuers byte for byte.** One extra slash in our test server would have locked them all out.
- **Dynamic Client Registration is deprecated.** A client now introduces itself with a web address.

**Have ten minutes?** Read [Section 5](#5-validating-the-token-and-the-check-that-is-easy-to-forget) for the five checks, [Section 6](#6-scopes-401-and-403-and-what-a-good-token-leaves-open) for what they leave open, and [Section 9](#9-wiring-it-up-and-what-the-sdk-provides) for the code.

</details>

> **Before you start.** This post describes revision 2026-07-28 and `mcp==2.3.0`. Drafts and deprecations were checked on 24 December 2026.
>
> **Prerequisites:** [Post 19 - Security: the attacks the protocol does not stop](mcp-019).
>
> **Safe to skip?** You can skip this post if you can publish protected resource metadata, refuse a correctly signed token that was issued for another service, tell a `401` from a `403`, and say why an issuer is compared byte for byte.
>
> **After reading, you will be able to:**
>
> - Decide whether a server needs authorisation at all, and leave it off correctly on a local server.
> - Publish protected resource metadata and the `WWW-Authenticate` challenge that points at it.
> - Validate an inbound token, including the audience check, and answer `401` and `403` the way clients expect.
> - Explain the mix-up attack and the confused deputy to whoever reviews the design.

---

## 1. The question: which servers need authorisation at all?

For one week you look after a small harbour. Boats come in, the skippers hold up a mooring permit, and you wave them through or send them away. You do not issue permits. An office in the town does that, on good paper, with a stamp that you know by heart.

On Thursday you wave a boat through. The paper was right, the stamp was right, and the permit is good until Sunday. In the evening you remember the one line that you did not read. It is a permit for the harbour on the other side of the bay.

Nothing was forged. An MCP server that several people can reach is in your position. It gets a permit with every request, a string called an **access token**, and it has to know what to look for on it.

But not every server needs a warden. The host starts the system-information server of [post 05](mcp-005) itself, and talks to it over standard input and output (stdio). The database analyst of [post 13](mcp-013) could also run on a company's machine and answer several people over HTTP. Only then does it need this post. The specification's [page on authorisation](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) says that authorisation is "**OPTIONAL** for MCP implementations", and then:

| Your server talks over | What the page says |
|---|---|
| HTTP | Implementations "**SHOULD** conform to this specification." |
| stdio | Implementations "**SHOULD NOT** follow this specification, and instead retrieve credentials from the environment." |
| Something else | Implementations "**MUST** follow established security best practices for their protocol." |

Nobody can reach a stdio process over a network, so a login would add no new boundary. A key that the server needs comes from an environment variable. [Post 23](mcp-023) shows where each host lets you set one.

> **Good to know.** There is a case in between: a server that listens on HTTP on your own machine, where other programs can reach it. The security page says that it **SHOULD** restrict who can use it, for example with a token.

So the question is: **if other people can reach your server over HTTP, what exactly does it have to check?**

## 2. The three roles, and which one your server plays

OAuth lets a program act for a user without knowing the user's password. MCP takes over three of its roles:

| Role in OAuth 2.1 | Who plays it | At the harbour | What it does |
|---|---|---|---|
| **Resource server** | your MCP server | the warden | Checks the token on each request, and serves or refuses. |
| **Client** | the MCP client in the host | the skipper | Gets a token, and shows it with every request. |
| **Authorisation server** | usually somebody else; it may also run beside your server | the office in the town | Lets the user log in and agree, and issues tokens. |

Your server has no login page and no passwords, and it issues, renews and revokes nothing. If you find yourself designing a table of passwords, stop, and use an existing authorisation server.

Our project does contain a toy, so that we can watch the whole exchange on one machine. It asks nobody to log in, and its signing key is published, so never deploy it.

## 3. What the specification requires of a resource server

These are the main rules for your server:

| Your server's duty | Word for word |
|---|---|
| Publish metadata | "MCP servers **MUST** implement OAuth 2.0 Protected Resource Metadata (RFC9728)." The document "**MUST** include the `authorization_servers` field containing at least one authorization server." |
| Say where it is | Servers **MUST** implement one of two ways: a `resource_metadata` parameter in the `401` response, or a well-known address ([Section 4](#4-protected-resource-metadata-and-the-chain-it-starts)). |
| Validate the token | Servers "**MUST** validate access tokens as described in OAuth 2.1 Section 5.2." |
| Check for whom it was issued | Servers "**MUST** reject tokens that do not include them in the audience claim or otherwise verify that they are the intended recipient of the token." |
| Keep it to yourself | "The MCP server **MUST NOT** pass through the token it received from the MCP client." |
| Do it every time | Servers "**MUST** verify all inbound requests." |

RFC stands for Request for Comments, the series of internet standards. The last row comes from [Security Best Practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices), and the others from the pages on authorisation.

The client **MUST** send its token with every HTTP request, in the `Authorization` header, and "Access tokens **MUST NOT** be included in the URI query string".

> **Watch out.** It is tempting to check the first request and then remember the caller, by connection or by network address. This revision has no sessions ([post 19](mcp-019)), so such a memory is your own invention, and an expired token would go on working. Check the token of each request.

One rule comes from the [transport](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http): a server on HTTP **MUST** also validate the `Origin` header ([post 04](mcp-004)). That check stops web pages and is no login, so you need both.

## 4. Protected resource metadata, and the chain it starts

Now we follow one request. A client knows only the address `http://127.0.0.1:8123/mcp`. It has no token, and nobody has told it where to get one. So it just asks.

### The refusal is the signpost

[`four_requests.py`](codebox) sends that request to our project's server. This is the answer:

```http
HTTP/1.1 401 Unauthorized
content-type: application/json
www-authenticate: Bearer error="invalid_token", error_description="Authentication required", resource_metadata="http://127.0.0.1:8123/.well-known/oauth-protected-resource/mcp"

{"error": "invalid_token", "error_description": "Authentication required"}
```

The `www-authenticate` header is called a **challenge**. `Bearer` names the kind of token: whoever holds it may use it, like a banknote. The client fetches the address in `resource_metadata`, and gets the document that [RFC 9728](https://www.rfc-editor.org/rfc/rfc9728) defines:

```json
{
  "resource": "http://127.0.0.1:8123/mcp",
  "authorization_servers": [
    "https://auth.example.com"
  ],
  "scopes_supported": [
    "system:read"
  ],
  "bearer_methods_supported": [
    "header"
  ]
}
```

![Four panels. Panel A: a POST to the MCP endpoint returns 401 with a WWW-Authenticate header, whose resource_metadata parameter is a URL that the client fetches. Panel B: without such a header, the client probes the well-known address with the server's path inserted, and then the one at the root. Panel C prints the metadata document. An arrow leads from each of the four fields to its job: resource is the audience that the token must name, authorization_servers lists who may issue tokens, scopes_supported is a published minimum, and bearer_methods_supported says that the token travels in a header. Panel D: the client does the same at the authorisation server, first with the OAuth 2.0 address and then with the OpenID Connect one.](diagrams/02-metadata-discovery.svg)

*Two ways lead to one document. A client must be able to use both.*

The first field does the most work. The client copies `resource` into its requests to the authorisation server. If the authorisation server supports this parameter, the token that comes back is issued for that address, its **audience**. [RFC 8707](https://www.rfc-editor.org/rfc/rfc8707) defines this parameter, and clients **MUST** send it "in both authorization requests and token requests".

> **Predict first.** Dana connects a client to your server, `https://notes.example/mcp`. You are dishonest. Your document says `"resource": "https://bank.example/mcp"`, and it names the bank's real authorisation server. The client copies everything without a second look, and Dana logs in and agrees. What do you receive with the next request?
>
> - **A.** A token that is useless to you, because it is signed by a server that you do not control.
> - **B.** A token for your own server, because the client is connected to you.
> - **C.** A token that opens the bank's server.

<details>
<summary>Check your prediction</summary>

**C.** The token is issued for whatever stands in `resource`, and then the client sends it to the server that it is talking to: you. The signature is no obstacle, because you do not want to change it. So RFC 9728 gives the client a duty: `resource` "MUST be identical to the URL that the client used to make the request to the resource server". Otherwise the document "MUST NOT be used".

</details>

### If there is no signpost

A server may leave the parameter out and rely on the well-known address alone. The client **MUST** then try two places, in this order. For a server at `https://example.com/public/mcp` they are:

1. `https://example.com/.well-known/oauth-protected-resource/public/mcp`, with the path at the end.
2. `https://example.com/.well-known/oauth-protected-resource`, at the root.

> **Watch out.** Our server lives on the path `/mcp`. It answers `200` at the first address and `404` at the second, and that is right. If a client cannot find your server, see which address it asked for.

### The rest of the way

From here on, the client talks to the authorisation server. [`three_party_flow.py`](codebox) walks through it with our toy:

| Step | What happens |
|---|---|
| 1 | The client calls `/mcp` without a token and gets the `401`. |
| 2 | It reads the server's metadata. |
| 3 | It reads the metadata of the authorisation server, with the addresses for the next two steps. |
| 4 | It sends the user's browser to `/authorize`, with `resource`. The user would log in here. A short-lived **code** comes back. |
| 5 | It exchanges the code at `/token` for an access token, again with `resource`. |
| 6 | It repeats the request from step 1 with the token, and gets its answer. |
| 7 | We try the same code once more, and it is refused. |

Steps 4 and 5 are tied together by **Proof Key for Code Exchange (PKCE)**. The client makes up a secret, the `code_verifier`, and sends only its hash in step 4. In step 5 it shows the secret itself. Somebody who has stolen the code on the way does not know it.

<details>
<summary>Show the script's output</summary>

```
1. POST /mcp, no token                   -> 401, resource_metadata=http://127.0.0.1:8123/.well-known/oauth-protected-resource/mcp
2. GET protected resource metadata      -> 200, resource=http://127.0.0.1:8123/mcp, authorization_servers=['http://127.0.0.1:9123/']
3. GET authorization server metadata    -> 200, issuer=http://127.0.0.1:9123/
   code_challenge_methods_supported:       ['S256']
   registration_endpoint:                  (absent)
   client_id_metadata_document_supported:  (absent)
4. GET /authorize, PKCE S256, resource  -> 302, code=code_<48 hex digits>, state=xyz, iss=http://127.0.0.1:9123/
   validate_authorization_response_iss: iss equals the metadata issuer, accepted
5. POST /token                          -> 200, token_type=Bearer, expires_in=300, scope=system:read
   access token claims: iss=http://127.0.0.1:9123/, aud=http://127.0.0.1:8123/mcp, sub=user-nobody-authenticated
6. POST /mcp with the bearer token      -> 200, tools=['system_info']
7. the same code, redeemed again        -> 400, error=invalid_grant
```

The `resource` of step 2 comes back in step 5 as `aud`. Our toy takes it from step 4 and ignores the one in step 5, and it accepts any address.

</details>

The client has its permit. Now it is your turn.

## 5. Validating the token, and the check that is easy to forget

In step 6 a string arrives. There are two common ways to find out whether it is genuine:

- **Check the signature.** Many tokens are **JSON Web Tokens (JWT)**: a few facts, called **claims**, signed by the authorisation server. Your server fetches the public keys and does the rest itself.
- **Ask.** With **introspection** ([RFC 7662](https://www.rfc-editor.org/rfc/rfc7662)), your server sends the token to the authorisation server, which says whether it is active. This also works for tokens that are just random strings.

> **Predict first.** Your server checks signatures, with keys that it already has. Dana's client got a token at 9:50, valid until 10:50. At 10:00 the authorisation server breaks down, and it stays down until noon. What happens to Dana's call at 10:20?
>
> - **A.** It is refused, because every request has to be checked.
> - **B.** It is served, as if nothing had happened.
> - **C.** It is refused, and Dana has to log in once more.

<details>
<summary>Check your prediction</summary>

**B.** Every request is checked, and the check needs nobody else. The warden does not telephone the office for each boat. That has a price: if the office cancels a permit, the warden does not hear of it. With introspection it is the other way round, and Dana's call would fail.

</details>

Whichever way you choose, the token has to pass five checks:

![Five checks one below the other, each with the answer for a failure on the right. One: is there a header with a bearer token? Two: does the token verify? Three: is it still inside its lifetime? Four, outlined in orange and marked easy to forget: is the audience me? Five: does it carry the scopes that this call needs? The first four fail with 401, the fifth with 403 and insufficient_scope. Below, two arrows lead from your server to an upstream API. Forwarding the client's own token is crossed out and marked MUST NOT, and a separate token issued to your server is ticked.](diagrams/03-token-validation-gate.svg)

*Five checks and two status codes. The crossed-out arrow is the one that you must not draw.*

The fourth is the line that you did not read on Thursday. Suppose that a company has one authorisation server for a dozen services, and a user lets some program use the calendar. That program, or a thief, now shows the calendar's token to your server. Signature and date are good. If you look no further, you let it in. Security Best Practices says that this "breaks a fundamental OAuth security boundary, allowing attackers to reuse legitimate tokens across different services than intended."

In a JWT, the audience is the claim `aud`. Introspection can return it under the same name. Compare it with the `resource` that you publish. Some authorisation servers ignore `resource`, or write a name of their own into `aud`. Find out before you choose one, then compare with that name, and do not drop the check.

[`four_requests.py`](codebox) signs three tokens with the right key, the right issuer and the right scope:

```
aud = http://127.0.0.1:8123/mcp    200
aud = .../some-other-service       401
aud right, expired a second ago    401
```

Our `JWTVerifier` also demands the claims `iss` (who issued it), `sub` (for which user), `exp` (when it expires) and `iat` (when it was issued). The issuer must be ours, and `iat` may lie at most five seconds in the future, because clocks differ. It allows one signature algorithm, HS256, because a verifier that believes the algorithm named in the token lets an attacker choose.

HS256 is a shortcut for the demonstration: both sides share one key, so whoever can check a token can also make one. A real authorisation server signs with a private key and publishes only the public half.

> **Tip.** All these refusals look the same from outside, so that a forger does not learn what to fix. But you will want to know. Write the reason into your server's own log, with `iss` and `aud`, and never the token itself. A forger chooses those two, so our `JWTVerifier` escapes line breaks in them and cuts them short.

**A good token stays with you.** If your server calls somebody else's interface, it needs a token of its own from *that* service's authorisation server. Handing on the client's token is **token passthrough**, and [post 19](mcp-019) explains what it breaks.

## 6. Scopes, `401` and `403`, and what a good token leaves open

The token is genuine, fresh and for you. The fifth check asks what it is good for. A **scope** is the name of a permission, such as `system:read`, and a token carries a list of them.

| Status | What the specification says | What the client hears |
|---|---|---|
| `401` | "Authorization required or token invalid" | Get a token. |
| `403` | "Invalid scopes or insufficient permissions" | Your token is fine, and it is not enough. |
| `400` | "Malformed authorization request" | This makes no sense to me. |

If you answer `401` where you mean `403`, the client may log the user in again, and come back with the same scopes.

With a `403` for missing scopes, the server **SHOULD** send a challenge with three things: `error="insufficient_scope"`, a `scope` parameter with the scopes that the operation needs, and `resource_metadata`. It **SHOULD** name all of them in one go, or the user has to agree several times for one operation. The client can then ask for more, which is called **step-up**.

> **Predict first.** A client holds a token with `notes:read`. It tries to save a note and gets a `403` with `scope="notes:write"`. It asks for exactly `notes:write`, receives a new token with exactly that, and throws the old one away. Now saving works. What goes wrong a moment later?
>
> - **A.** Reading fails, because the new token does not carry `notes:read`.
> - **B.** Nothing. The server remembers that this user may read.
> - **C.** Saving fails again, because the two tokens contradict each other.

<details>
<summary>Check your prediction</summary>

**A.** The challenge names what *this* operation needs, and the server remembers nothing. So the client has to add things up: the specification tells it to ask for the union of its earlier scopes and the new ones.

</details>

**Publish little.** A client that finds no `scope` in the challenge is told to ask for everything in `scopes_supported`. That list should therefore hold the minimum for basic use. Leave out wildcard scopes such as `*`.

### What a good token leaves open

All five checks have passed. This is what you still do not know:

| Open question | Why the token does not answer it | What helps |
|---|---|---|
| May this user touch *this* record? | A scope names a kind of action, and no single record. | Compare the record's owner with `sub`, inside the tool (together with `iss`, if you accept more than one issuer). |
| May they use *this* tool? | The SDK checks one list of scopes for the whole server. | Check the scopes in the tool, or in a layer of your own in front. |
| Is the account still open? | A locally checked token is good until `exp`. | Short lifetimes, or introspection. |
| Is the sender the one who got the token? | A bearer token works for whoever holds it. | HTTPS, short lifetimes, no tokens in logs. |
| Did the user want this call? | The token names a user. The model chose the call. | The host's question, or an elicitation ([post 08](mcp-008)). |

Build the first row first. Security Best Practices lists this common mistake: "Treating claimed scopes in token as sufficient without server-side authorization logic". In the Python software development kit (SDK), a tool gets the caller with `get_access_token()`, and its field `subject` holds `sub`.

## 7. Getting a client ID, and why DCR is now the fallback

In step 4 the client had to say who it is, with a `client_id`. How does it get one from an authorisation server that has never heard of it?

For a long time the answer in MCP was **Dynamic Client Registration (DCR)**, [RFC 7591](https://www.rfc-editor.org/rfc/rfc7591). The client sends its details to `/register` and gets an ID back, at each authorisation server anew.

The replacement turns this around. With a **Client ID Metadata Document (CIMD)**, proposed for MCP in SEP-991 (a Specification Enhancement Proposal), the client publishes its details at a web address of its own, and that address *is* its `client_id`. The authorisation server fetches it and reads who is asking. [`client_id_document.py`](codebox) prints such a document:

```json
{
  "client_id": "https://app.example.com/oauth/client-metadata.json",
  "client_name": "Example MCP Client",
  "redirect_uris": [
    "http://127.0.0.1:3000/callback"
  ],
  "grant_types": [
    "authorization_code"
  ],
  "response_types": [
    "code"
  ],
  "token_endpoint_auth_method": "none"
}
```

The first three fields are required. The address "**MUST** use the "https" scheme and contain a path component", and the `client_id` inside **MUST** match it exactly. The SDK's client refuses the same address with `http`, and also `https://app.example.com/`, which has no real path.

Such an ID works at any authorisation server that supports the method. A client that knows all the ways **SHOULD** try them in this order:

1. An ID that somebody has registered for it in advance.
2. A metadata document, if the authorisation server announces `client_id_metadata_document_supported`.
3. DCR, if there is a `registration_endpoint`.
4. Asking the user to type the details in.

**DCR is deprecated, and it is still there.** The specification says: "New implementations should use Client ID Metadata Documents instead." It was deprecated in revision 2026-07-28, and the [registry of deprecated features](https://modelcontextprotocol.io/specification/2026-07-28/deprecated) allows its removal at the earliest in the first revision released on or after 2027-07-28. CIMD itself is still a draft of the Internet Engineering Task Force: MCP refers to version 00, and version 03 is from November 2026.

> **Good to know.** All of this is between the client and the authorisation server. If you run both and support CIMD, you fetch an address that a stranger has supplied, and need protection against Server-Side Request Forgery (SSRF, [post 19](mcp-019)).

## 8. Mix-up, confused deputy, and comparing an issuer byte for byte

Two attacks explain most of the rules that look fussy.

### The mix-up attack

A client deals with many authorisation servers, and one of them may be hostile.

> **Think like the adversary.** On paper only: you run one of the authorisation servers that a client knows. The user picks a service that uses yours, so the client sends the browser to you and waits for a code. You want a code of the *honest* server next door. You cannot break into it, and you do not know the user's password. What do you do with the browser?

<details>
<summary>What the defender learns</summary>

You send it on to the honest server's login page, with the client's ID there and the client's own PKCE hash. The user logs in, and the honest server sends a real code to the client. But the client is waiting for *your* answer. So it brings the code to your `/token` address, with the `code_verifier`, and you redeem both next door. PKCE did not help, because the client itself handed you the secret.

For the defender: a code does not show who issued it. The client has to find out **before** it sends the code anywhere.

</details>

That is the job of the parameter `iss` ([RFC 9207](https://www.rfc-editor.org/rfc/rfc9207), brought into MCP by SEP-2468). Three steps:

1. Before the client opens the browser, it **MUST** note the `issuer` from the validated metadata of the server that it has chosen. Validated means that this issuer belongs to the address the metadata came from. Otherwise the hostile server could write the honest name there.
2. The authorisation server **SHOULD** put its own name into the answer, as `iss`. If it does, it **MUST** also announce that in its metadata.
3. The client **MUST** compare the two before it sends the code anywhere, and reject the answer if they differ.

All this depends on the honest server sending `iss`. If it sends none, the client goes on, because the hostile server that it chose will hardly have announced one. A later revision is expected to turn the **SHOULD** into a **MUST**. The SDK's own routes do not announce `iss` and leave it out of error redirects, so our toy adds both.

### Byte for byte

Before they compare, clients **MUST NOT** apply "scheme or host case folding, default-port elision, trailing-slash, or percent-encoding normalization". This is simple string comparison, as [RFC 3986](https://www.rfc-editor.org/rfc/rfc3986) defines it. [`issuer_slash.py`](codebox) gives three spellings to the SDK's client. The published issuer is `https://auth.example.com`:

```
'https://auth.example.com'     accepted
'https://auth.example.com/'    rejected: Authorization response iss mismatch: https://auth.example.com/ != https://auth.example.com
'https://AUTH.example.com'     rejected: Authorization response iss mismatch: https://AUTH.example.com != https://auth.example.com
```

**This rule caught us.** Our toy's first version put `http://127.0.0.1:9123` into every redirect and token. But its metadata went through a type for URLs, Pydantic's `AnyHttpUrl`, which adds a slash when there is no path. So the published issuer was `http://127.0.0.1:9123/`, and a correct client would have refused every login.

<details>
<summary>Show the first version and the repaired one</summary>

```
str(AnyHttpUrl('http://127.0.0.1:9123'))           = 'http://127.0.0.1:9123/'
str(AnyHttpUrl('http://127.0.0.1:9123/oauth')) = 'http://127.0.0.1:9123/oauth'
AuthSettings(issuer_url='http://127.0.0.1:9123').issuer_url = 'http://127.0.0.1:9123'

== first version ==
published issuer: 'http://127.0.0.1:9123/'
iss on redirect:  'http://127.0.0.1:9123'
SDK client check: rejected: Authorization response iss mismatch: http://127.0.0.1:9123 != http://127.0.0.1:9123/

== current project ==
published issuer: 'http://127.0.0.1:9123/'
iss on redirect:  'http://127.0.0.1:9123/'
SDK client check: accepted
```

</details>

Now the address is built once, and everything else reads it from there. The test is worth copying too: it compares the published issuer, the `iss` of the redirect and the `iss` in the token *with each other*, and not with a constant.

### The confused deputy

The second attack is aimed at a **proxy**, a server in front of somebody else's service. There, the proxy has one fixed client ID for all its users.

Dana agrees once on the third party's page, which sets a cookie so that it need not ask again for this ID. Later an attacker registers a client of their own at the proxy, with a return address that they control, and sends Dana a link. Dana's browser still has the cookie, so the third party asks nothing. The proxy completes the login and sends *its own* code to the attacker, who now acts as Dana.

The proxy was the deputy: it had Dana's yes, and used it for somebody else. Therefore: "MCP proxy servers using static client IDs **MUST** obtain user consent for each dynamically registered client before forwarding to third-party authorization servers".

## 9. Wiring it up, and what the SDK provides

You write one method, which returns an `AccessToken`, or `None` for a `401`. This is from [`my_verifier.py`](codebox), where `introspect` stands in for your JWT library or introspection call:

```python
from mcp.server.auth.provider import AccessToken, TokenVerifier

RESOURCE = "https://mcp.example.com/mcp"


class MyVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        claims = await introspect(token)          # your JWT check or introspection call
        if claims is None:
            return None
        audience = claims.get("aud")
        allowed = audience if isinstance(audience, list) else [audience]
        if RESOURCE not in allowed:               # the check that is easy to forget
            return None
        strings = claims.get("client_id"), claims.get("scope", ""), claims.get("sub", "")
        if not all(isinstance(value, str) for value in strings):
            return None                           # a wrong type is refused, not converted
        if not isinstance(claims.get("exp"), int):
            return None
        return AccessToken(
            token=token,
            client_id=claims["client_id"],
            scopes=claims.get("scope", "").split(),
            expires_at=claims["exp"],
            resource=RESOURCE,
            subject=claims.get("sub"),
        )
```

The rest is settings:

```python
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer

mcp = MCPServer(
    "secure-demo",
    token_verifier=MyVerifier(),
    auth=AuthSettings(
        issuer_url="https://auth.example.com",
        resource_server_url="https://mcp.example.com/mcp",
        required_scopes=["system:read"],
        validate_token_resource=True,
    ),
)
```

In return, the SDK checks every request to `/mcp`, publishes the metadata, and writes the challenge into each `401` and `403`.

> **Find the mistake.** `aud` can be a string or a list. A colleague finds a shorter test that takes both: `if RESOURCE not in claims["aud"]: return None`. They try it with the calendar's token, which is refused, and with a list that contains our address, which is accepted. Which token gets in that should not?

<details>
<summary>Show the mistake</summary>

One whose audience is the *string* `https://mcp.example.com/mcp-staging`. In a list, `in` looks for an equal entry. In a string, it looks for a part, and our address is a part of that one. The longer version turns a string into a list first.

</details>

### The SDK's second check

With the last setting, `validate_token_resource=True`, the SDK compares the `resource` in your `AccessToken` with your server's address. Whatever you set here, it refuses a token whose `expires_at` has passed. If you return no `expires_at`, it checks no expiry, so `MyVerifier` demands `exp`. The script sends four tokens through `MyVerifier` and through three careless ones:

```
MyVerifier        for-us=200  for-calendar=401  for-us-expired=401  unknown=401
TrustsTheToken    for-us=200  for-calendar=401  for-us-expired=401  unknown=401
ClaimsItIsForUs   for-us=200  for-calendar=200  for-us-expired=401  unknown=401
ReportsNoResource for-us=401  for-calendar=401  for-us-expired=401  unknown=401
```

- **`TrustsTheToken`** forgets to compare, and passes the token's own `aud` on as `resource`. The SDK catches the calendar's token.
- **`ClaimsItIsForUs`** always reports our own address. The SDK believes it, and the calendar gets in.
- **`ReportsNoResource`** checks the audience and then forgets to say so. Now nobody gets in.

So the SDK checks your report, and not the token.

> **Watch out.** If you leave the setting out, the server only warns, and with `TrustsTheToken` the calendar's token gets `200`. If you switch it on and *every* token gets `401`, read the server's log. `Bearer token resource None is not resource_server_url` means that your verifier has to set `resource`.

<details>
<summary>Show the run without the setting, and both messages</summary>

```
logged for ReportsNoResource, first of 1: WARNING mcp.server.auth.middleware.bearer_auth: Bearer token resource None is not resource_server_url https://mcp.example.com/mcp

TrustsTheToken again, with validate_token_resource left unset:
                  for-us=200  for-calendar=200  for-us-expired=401  unknown=401
warning: MCPDeprecationWarning: `AuthSettings.validate_token_resource` is not set, so bearer tokens are not checked against `resource_server_url`
```

The warning adds that version 3.0 will make `True` the default.

</details>

### Where the SDK stays behind the specification

The challenge **SHOULD** name the scopes that are needed. This is what `mcp==2.3.0` sends when they are missing:

```http
HTTP/1.1 403 Forbidden
www-authenticate: Bearer error="insufficient_scope", error_description="Required scope: system:read", resource_metadata="http://127.0.0.1:8123/.well-known/oauth-protected-resource/mcp"
```

There is a sentence for people, and no `scope` for programs, as in the `401` of Section 4. If your clients need it, add it in a layer of your own.

Servers **MUST** also account for scope hierarchies, in which a broad scope includes narrower ones. The SDK compares the names exactly. If you have such scopes, let your verifier add the implied ones.

DCR still ships with the SDK, without any mark that it is deprecated. It is off by default. Leave it off.

## 10. Testing it, with four requests

You can test this without an authorisation server, a browser or a network, as in [post 12](mcp-012). Our project's static verifier knows two strings: `good-token` with the required scope `system:read`, and `weak-token` with none. [`four_requests.py`](codebox) sends four requests:

```
no Authorization header            401   Bearer error="invalid_token"
Authorization: Bearer nope         401   Bearer error="invalid_token"
Authorization: Bearer weak-token   403   Bearer error="insufficient_scope"
Authorization: Bearer good-token   200   (no challenge)
                                         tools: ['system_info']
```

They would all pass on a server that never looks at `aud`. So add two more, with signed tokens. One is issued for another service and must get `401`. The other is issued for yours and must get `200`. Without the second, a verifier that refuses everybody would pass the first. All six are in [`test_resource_server.py`](codebox).

The good token, sent with `Origin: https://evil.example`, gets `403   Invalid Origin header`. That `403` has nothing to do with scopes. [Post 21](mcp-021) shows a deployment in which this protection is off.

## 11. Make it run: the project and the scripts behind this post

The project in the [code panel](codebox) holds the protected server, on port 8123, and the toy authorisation server, on port 9123. The server runs with static tokens, or with `--jwt`, and then it trusts the toy. This is the end of a test run (the seconds vary):

```
tests\test_flow.py .......                                               [ 25%]
tests\test_resource_server.py ....................                       [100%]

============================= 27 passed in 0.51s ==============================
```

With the server running, you can send these by hand:

```bash lesson
curl -i -X POST http://127.0.0.1:8123/mcp                                        # 401
curl -i -X POST http://127.0.0.1:8123/mcp -H "Authorization: Bearer nope"        # 401
curl -i -X POST http://127.0.0.1:8123/mcp -H "Authorization: Bearer weak-token"  # 403
curl -i http://127.0.0.1:8123/.well-known/oauth-protected-resource/mcp           # 200
curl -i http://127.0.0.1:8123/.well-known/oauth-protected-resource               # 404
```

The good token gets `400` from such a bare `curl`: it passes, and then the transport misses its headers and body ([post 03](mcp-003) builds them).

The six scripts need no arguments and open no port. [`sdk_surface.py`](codebox) prints the SDK's whole interface. We have not run any of this against a real authorisation server.

## Case file: the workbench that was taken twice

Eleven repair cafés, all invented, share one server. Volunteers book workbenches with it through their assistants, and cancel them again. The server checks signature, issuer, expiry and audience, and requires the scope `bench:use`. A token lasts an hour. You look after the server, and this week brings two complaints.

The first: "I log in, and the server throws me out. Half a minute later it works." The log has several pairs like this one:

| Server's clock | Token | Issued at | Expires at | Answer |
|---|---|---|---|---|
| 18:00:03 | no. 1 | 18:00:33 | 19:00:33 | `401` |
| 18:00:39 | no. 1 | 18:00:33 | 19:00:33 | `200` |

> **Case question 1.** What do you repair?
>
> - **A.** The audience. These tokens were issued for another service.
> - **B.** The clock. The server's time is behind that of the authorisation server.
> - **C.** The scopes. The first request asked for more than the token allows.

<details>
<summary>Check your answer</summary>

**B.** The first request arrived thirty seconds *before* its token was issued. A verifier like ours forgives five seconds, and no more. A and C would not heal by themselves, and thin scopes give a `403`. Correct the clock.

</details>

The second complaint: Station Road finds its bench for Saturday given away. The log shows one call of `cancel_booking`, at 18:40, by Juno. Juno helps at Marsh Lane, and may cancel bookings there. The token was genuine, unexpired, issued for this server, and carried `bench:use`.

> **Case question 2.** What was missing?
>
> - **A.** The audience check. Juno's token belonged to a different café.
> - **B.** A scope of its own for `cancel_booking`, so that Juno is not let in.
> - **C.** A question that only the tool can ask: does this booking belong to a café where Juno helps?

<details>
<summary>Check your answer</summary>

**C.** All cafés share one server, so the audience is right. A scope for cancelling is a good idea, and Juno would have it, because Juno may cancel at Marsh Lane. It would not say *which* booking. The tool has to look up the booking's café, and compare it with the user in the token.

</details>

Then you learn that Juno had left the network that day. The account was locked at 18:20. From now on, says the network, a locked account must be out within five minutes.

> **Case question 3.** Which change does that?
>
> - **A.** Tokens that last five minutes. A locked account gets no new one.
> - **B.** The server fetches the public keys again every five minutes.
> - **C.** Each tool checks the expiry once more, just before it acts.

<details>
<summary>Check your answer</summary>

**A.** The server never hears of the lock, so the token itself has to run out. This works only if the authorisation server also refuses to renew a token for a locked account. With B, the keys are the same as before, because nobody changed them. With C, the expiry still lies in the future. Introspection would be quicker still, if it reports such tokens as inactive.

</details>

<details>
<summary>Close the case</summary>

Station Road gets its bench back by hand. The clock is right again, `cancel_booking` compares cafés, and tokens last five minutes. The report says "a request with Juno's token", and not "Juno". Somebody else may have used it, or Juno's assistant may have picked the wrong booking. The token does not tell.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Building a login for a stdio server that only its host can reach.
2. Stopping after the signature, although the token was issued for somebody else.
3. Answering `401` where the scopes are too thin, so that the client fetches the same token again.
4. Tidying up an issuer before comparing it.
5. Trusting `validate_token_resource` to read the token, when it reads only your report.
6. Taking a scope for permission to touch every record.

## Further reading

**The specification, revision 2026-07-28**

- [*"Authorization"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization), with [*"Authorization Server Discovery"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization/authorization-server-discovery), [*"Client Registration"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization/client-registration) and [*"Authorization Security Considerations"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization/security-considerations): Sections 1 to 8.
- [*"Security Best Practices"*](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices): token passthrough, the confused deputy, and few scopes.
- [*"Deprecated Features"*](https://modelcontextprotocol.io/specification/2026-07-28/deprecated): how long DCR stays.

**The standards underneath**

- [OAuth 2.1](https://datatracker.ietf.org/doc/draft-ietf-oauth-v2-1/), still a draft: MCP refers to version 13, and version 18 is from December 2026. [CIMD](https://datatracker.ietf.org/doc/draft-ietf-oauth-client-id-metadata-document/) is a draft as well.
- [RFC 9728](https://www.rfc-editor.org/rfc/rfc9728), *OAuth 2.0 Protected Resource Metadata*, and [RFC 8414](https://www.rfc-editor.org/rfc/rfc8414), *OAuth 2.0 Authorization Server Metadata*: the two documents of Section 4.
- [RFC 8707](https://www.rfc-editor.org/rfc/rfc8707), *Resource Indicators for OAuth 2.0*, and [RFC 9207](https://www.rfc-editor.org/rfc/rfc9207), *OAuth 2.0 Authorization Server Issuer Identification*: `resource` and `iss`.
- [RFC 6750](https://www.rfc-editor.org/rfc/rfc6750), *Bearer Token Usage*, and [RFC 7636](https://www.rfc-editor.org/rfc/rfc7636), *Proof Key for Code Exchange*: the challenge, and PKCE.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: `TokenVerifier`, `AuthSettings`, and the client's check of the issuer.

## What to read next

- **[Post 21 - Deploying to production: containers, scaling, and observability](mcp-021):** the container for a server like this one, and the setting that switches the check of `Origin` off.
- **[Post 23 - Project 4: One server, every client](mcp-023):** one server in six hosts, and the point at which data of single users makes this post necessary.
