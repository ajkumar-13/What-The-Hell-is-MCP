# 22 - Publishing: the registry, server.json, and MCPB bundles

> **TL;DR.** Your server works, and a stranger would like to use it. In this post we take the first server of this series from its repository to that stranger's machine: with a file called `server.json`, the registry of the Model Context Protocol (MCP), and a bundle that installs with a double click. Nothing is really published. At every step somebody proves something, and it is seldom what the stranger wants to know.

![Four routes from one repository to a user's machine, each drawn as three boxes: a package plus a registry entry that the host runs with uvx; a remote deployment whose entry carries a URL; a .mcpb release file with an optional entry that carries its hash; and, greyed, a git clone with a configuration file edited by hand. A dashed band behind the middle column marks what the registry stores, and three chips below name its limits: preview, minimal-to-no moderation, and entries that are hidden and not erased.](diagrams/01-distribution-paths.svg)

*Four routes out of one repository. The dashed band is all that the registry stores: descriptions of three routes, and the code of none.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **The registry stores a description, and no code.** Hiding an entry does not touch a package that somebody has installed.
- **An entry proves control of a name.** It says nothing about safety: servers with known vulnerabilities stay listed.
- **For most packages there is a second proof.** The package itself has to name the server. Bundles and remote addresses have no such marker.
- **The schema is not the whole rule.** A version such as `^0.2.0` passes it, and the registry refuses it.
- **A workflow can publish without a stored secret.** Its login covers every server of the repository's owner.
- **A hash fixes the bytes.** Sign first and hash afterwards. Whoever can publish for you can publish a new hash too.

**Have ten minutes?** Read [Section 4](#4-namespaces-and-proving-ownership) for the proofs, [Section 6](#6-automating-it-with-no-stored-secret) for the release, and [the end of Section 7](#what-each-proof-is-worth) for what each proof is worth.

</details>

> **Before you start.** The registry is a preview, and its rules change. Every fact about it and about bundles was read at its source on 24 December 2026.
>
> **Prerequisites:** [Post 21 - Deploying to production: containers, scaling, and observability](mcp-021).
>
> **Safe to skip?** You can skip this post if you can write a `server.json` that passes `mcp-publisher validate`, publish it from GitHub Actions with no stored token, and say what a registry listing does not guarantee.
>
> **After reading, you will be able to:**
>
> - Write a `server.json` that validates against the current schema and matches the package metadata it points at.
> - Prove ownership of a namespace by GitHub identity, a DNS record, or a file on the publisher's own domain.
> - Automate publishing from continuous integration with GitHub OpenID Connect and no stored secret.
> - Say precisely what the registry promises a consumer, and what a listing does not prove.
> - Lay out an MCPB bundle and give a registry entry the `fileSha256` of the exact file users download.

---

## 1. The question: what does it take for a stranger to install a server?

There is a finished manuscript in your drawer. Friends who visit may read it. Then you have it printed, and a library adds a card to its catalogue: title, author, shelf. Now a stranger can find the book. The card is correct in every detail, and it does not say whether the book is any good.

Our server from [post 05](mcp-005) is still in the drawer. To run it, you clone the repository, call `uv sync`, and paste a path into a configuration file. A stranger needs one of the other three routes:

| Route | What the user does | Who hosts the code |
|---|---|---|
| Clone and configure by hand | Reads the README, edits a JavaScript Object Notation (JSON) file | The git host |
| Package, plus a registry entry | Lets the host run `uvx mcp-system-info` or similar | The Python Package Index (PyPI), npm, a container registry |
| Remote server | Connects the host to a Uniform Resource Locator (URL) | The publisher |
| MCP Bundle (MCPB) | Double-clicks a `.mcpb` file | A GitHub or GitLab release |

The MCP Registry is the catalogue. Its [About page](https://modelcontextprotocol.io/registry/about) says that it "focuses on namespace authentication and metadata hosting", and leaves the scanning of code to others. Its main readers are the marketplaces that build on it ([post 01](mcp-001)).

So two questions go with us: **how does the server get to the stranger, and what does the stranger know about it when it arrives?**

## 2. Read this before relying on it

**The registry is a preview.** Every page of its documentation opens with the same warning: "The MCP Registry is currently in preview. Breaking changes or data resets may occur before general availability." Its programming interface has been frozen at v0.1 since 24 October 2025, "[f]or the next month or more", says the [README](https://github.com/modelcontextprotocol/registry).

**Do not count on moderation.** The [moderation policy](https://modelcontextprotocol.io/registry/moderation-policy) says that "consumers should assume minimal-to-no moderation". It sorts what can be wrong with a server into two lists:

| Removed | Not removed |
|---|---|
| Illegal content | "Low-quality or buggy servers" |
| Malware | "Servers with security vulnerabilities" |
| Spam | "Servers that do the same thing as other servers" |
| Servers that do not function | "Servers that provide or contain adult content" |

The [terms of service](https://modelcontextprotocol.io/registry/terms-of-service) agree: the registry comes "as is", and "we highly recommend that you evaluate each MCP server". [Post 19](mcp-019) shows why.

> **Good to know.** By its change log, the registry now compares npm, PyPI, NuGet and Cargo packages with the malware records of OSV.dev, a public database of vulnerabilities. At first a match is only reported to the maintainers, and the entry goes through. Container images, bundles, and ordinary vulnerabilities are not covered.

**What you publish stays.** A published version cannot be edited. You can only set its **status** to `active`, `deprecated` or `deleted`.

> **Predict first.** You find a serious hole in version 0.2.0 of your server, and set its entry to `deleted`. A stranger installed that version from PyPI last month. What changes for them?
>
> - **A.** Their host stops the server at the next start, because the entry is gone.
> - **B.** Their launcher replaces it with the version before.
> - **C.** Nothing. The server goes on running, hole included.

<details>
<summary>Check your prediction</summary>

**C.** The registry never had the code, so it has nothing to take away. The package is still on PyPI and on the stranger's disk. Pulling a card from the catalogue does not empty anybody's bookshelf. You still have to publish a repaired package and tell people.

</details>

Even the card does not vanish. By the [FAQ](https://modelcontextprotocol.io/registry/faq), `deleted` hides a server from normal listings, and anybody can still ask for it with `include_deleted=true`: "Server metadata is never permanently removed from the registry." The policy makes an exception for extreme cases.

> **Watch out.** Before you publish, read `server.json` once more for what should not be in it, such as an internal address or a private name. The old version stays readable beside every new one.

## 3. `server.json`, field by field

This file is the card. Its form is fixed by a JSON Schema whose date is part of the address. The current one is from 11 December 2025:

```text
https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json
```

| Field | Required | What to know |
|---|---|---|
| `name` | yes | A reversed domain name, exactly one `/`, then the server. 3 to 200 characters |
| `description` | yes | 1 to **100** characters, so one short sentence |
| `version` | yes | The server's own release version, up to 255 characters |
| `title` | no | A display name, up to 100 characters |
| `repository` | no | If present, it needs `url` and `source`. `id` and `subfolder` are optional |
| `packages` | no | Where the code lies. Each needs `registryType`, `identifier` and `transport` |
| `remotes` | no | For a hosted server: a type and a URL, which may contain variables |

This is the file of our server, with the address of the repository shortened:

```json
{
  "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
  "name": "io.github.ajkumar-13/system-info",
  "title": "System Info",
  "description": "Reports CPU, memory, disk, and process facts about the machine it runs on",
  "version": "0.2.0",
  "websiteUrl": "<repository URL>",
  "repository": {
    "url": "<repository URL>",
    "source": "github",
    "subfolder": "posts/05-first-server/snippets/project/first-server"
  },
  "packages": [
    {
      "registryType": "pypi",
      "registryBaseUrl": "https://pypi.org",
      "identifier": "mcp-system-info",
      "version": "0.2.0",
      "runtimeHint": "uvx",
      "transport": {
        "type": "stdio"
      }
    }
  ]
}
```

`name` belongs to the registry and `identifier` to PyPI, and only the second can be installed. `subfolder` is there because the project is one folder of a larger repository, and a reader should not have to search.

> **Good to know.** Besides `stdio` and `streamable-http`, `transport.type` accepts `sse`, which MCP has [deprecated](https://modelcontextprotocol.io/specification/2026-07-28/deprecated) since revision 2025-03-26. Publish it [only for existing clients](https://modelcontextprotocol.io/registry/remote-servers).

### Checking the file

[`check_server_json.py`](codebox) works offline. It tests our file against a copy, made by hand, of the constraints in the table. Then it compares the file with the package:

```text
errors: none

== the entry against the package it points at ==
ok   identifier equals the pyproject name: 'mcp-system-info'
ok   top-level version equals the pyproject version: '0.2.0'
ok   package version equals the pyproject version: '0.2.0'
ok   README is the package description on PyPI: 'README.md'
ok   mcp-name marker in the README equals name: 'io.github.ajkumar-13/system-info'
```

Section 4 explains the last line. The script also breaks two copies on purpose, one with a long description and one with a name that has no namespace:

```text
description of 106 characters:
  description (maxLength 100): <106 characters> is too long
name 'system-info':
  name (pattern): 'system-info' does not match '^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$'
```

> **Find the mistake.** A colleague opens the published schema. Under `version` it says: "Version ranges are rejected (e.g., '^1.2.3', ...". The colleague concludes: "We validate against the schema before every release. So an entry with the version `^0.2.0` cannot get past us." What is overlooked here?

<details>
<summary>Show the mistake</summary>

**The sentence stands in a `description`, and a description is for people.** The part that a validator applies asks for a string of at most 255 characters, and `^0.2.0` is one. We tried it: the published schema and our copy both let it through. The registry does refuse it, by a rule in its own program.

</details>

So there are three checks: the schema, the registry's own rules, and the comparison with the package. Our script does the first in part, the last for one project, and the middle one not at all. The real check comes in Section 5.

If you write a host, heed a warning in the schema. An entry can list command-line arguments, and "a malicious argument value like ';rm -rf ~/Development' could execute dangerous commands." Start servers without a shell.

## 4. Namespaces, and proving ownership

The part of `name` before the slash is the **namespace**, and you have to show that it is yours. The [Authentication page](https://modelcontextprotocol.io/registry/authentication) accepts two kinds of proof:

| You prove control of | Names you may use |
|---|---|
| a GitHub account | `io.github.username/*` or `io.github.orgname/*` |
| a domain | `com.example.*/*` |

For GitHub you log in. For a domain you make a pair of keys, publish the public one, and sign with the private one. The public key goes into a `TXT` record of the Domain Name System (DNS), directly at the domain:

```text
example.com. IN TXT "v=MCPv1; k=ed25519; p=${PUBLIC_KEY}"
```

Or you put the text between the quotes into a file at `https://example.com/.well-known/mcp-registry-auth`. The key is of the type Ed25519, with a private key of 64 hexadecimal characters, or ECDSA P-384, with 96. For the second you must add `--algorithm ecdsap384` when you log in.

> **Predict first.** Mallory has a real GitHub account and logs in correctly. Mallory's `server.json` is called `io.github.mallory/system-info`, and its `identifier` is your package on PyPI, `mcp-system-info`. What does the registry do?
>
> - **A.** It refuses, because the README of your package names your server.
> - **B.** It accepts, because the namespace belongs to Mallory.
> - **C.** It accepts, and marks the package as not confirmed.

<details>
<summary>Check your prediction</summary>

**A.** Your package contains the line `mcp-name: io.github.ajkumar-13/system-info`, and Mallory cannot change your README. But nothing here stops Mallory from copying your code into another package, with another marker.

</details>

### The second proof lies in the package

The [Package Types page](https://modelcontextprotocol.io/registry/package-types) says where each type of package carries its marker:

| Type | What the registry looks for |
|---|---|
| npm | `"mcpName": "io.github.user/x"` in `package.json` |
| PyPI, NuGet | `mcp-name: io.github.user/x` in the README, which may be hidden in a comment |
| Cargo | the same text in the README, visible, because crates.io removes comments |
| Container image (OCI) | `LABEL io.modelcontextprotocol.server.name="..."` |
| MCPB | no marker: a release address on GitHub or GitLab that contains `mcp`, and a `fileSha256` |

Ours is a comment in [`README.md`](codebox), directly under the heading, and `pyproject.toml` sends that README to PyPI.

> **Watch out.** Write the marker before you upload the package. If it is missing or names another server, the registry answers "Registry validation failed for package". By then the version is on PyPI, which takes no version twice, so a forgotten comment costs a release. Not even a full stop may stick to the name.

**Look at what has no marker.** For a bundle, the registry checks the form of the address and that something answers there. It does not ask whose file it is. For a remote server, it "does **not** verify that you control the remote URL", and several entries may name the same one. Of the link in `repository`, too, its [code](https://github.com/modelcontextprotocol/registry) checks only the form.

## 5. Publishing with the CLI

`mcp-publisher` is the registry's command-line interface (CLI), from a release on GitHub (1.8.41 when we looked) or with `brew install mcp-publisher`.

![Five command boxes from left to right: init, validate, login, publish and status. Below publish, two panels: the namespace, proved by a GitHub login, a DNS TXT record or a well-known file, and the package, which names the server in a marker, while bundles and remotes have none. A lower track shows the same flow in continuous integration, with the id-token write permission and a login github-oidc line, beside two errors that are easy to meet.](diagrams/02-publish-flow.svg)

*Five commands, and two separate checks when you publish. The marker for the second one lies in the package.*

The [command reference](https://github.com/modelcontextprotocol/registry/blob/main/docs/reference/cli/commands.md) lists them:

```bash lesson
mcp-publisher init                           # write a server.json template
mcp-publisher validate [file]                # default ./server.json
mcp-publisher login <method> [...]
mcp-publisher publish [PATH]
mcp-publisher logout
mcp-publisher status --status <active|deprecated|deleted> [--message M] [--all-versions] <name> [version]
```

**`validate`** applies the schema and the registry's own rules, names every problem at once, and publishes nothing. It is not an offline check, though: it sends your file to the registry and prints the answer.

<details>
<summary>Show a failed validation, from the command reference</summary>

We have left out the status symbol and one long reference.

```text
$ mcp-publisher validate custom-server.json
Validation failed with 2 issue(s):

1. [error] repository.url (schema)
   '' has invalid format 'uri'

2. [error] name (semantic)
   server name must be in format 'dns-namespace/name'
   Reference: invalid-server-name
```

"Semantic" means one of the registry's own rules.

</details>

**`login`** has a form for each proof:

```bash lesson
mcp-publisher login github
mcp-publisher login dns  --domain=example.com --private-key-file=PATH
mcp-publisher login http --domain=example.com --private-key-file=PATH
mcp-publisher login github-oidc
```

The first shows a code that you enter on GitHub's website. The last is for workflows (Section 6). There is also `--private-key=HEX_KEY`, but a key that you type can stay in the history of your shell.

> **Watch out.** `login github` gives you your personal namespace only. For an organisation you must be one of its owners, and at present this login cannot show that ([issue 1468](https://github.com/modelcontextprotocol/registry/issues/1468)). Publish from GitHub Actions instead, or pass a personal access token with `--token`.

**`publish`** comes after the package has been uploaded, because the registry looks for the marker there. To see the result, search `https://registry.modelcontextprotocol.io/v0.1/servers?search=...`.

**`status`** is all that you can change afterwards. A deprecated version stays in the listings with your message:

```bash lesson
mcp-publisher status --status deprecated --message "Please upgrade to 2.0.0" io.github.user/my-server 1.0.0
mcp-publisher status --status deprecated --all-versions --message "Project archived" io.github.user/my-server
```

## 6. Automating it, with no stored secret

A release by hand depends on what you remember on a Friday evening. So we leave it to continuous integration (CI): GitHub Actions runs a workflow, a list of steps, when a version tag is pushed. The job must log in to PyPI and to the registry, and the usual way is a password stored in the repository.

With **OpenID Connect (OIDC)**, GitHub gives the running job a short-lived token, signed by GitHub, that says where the job comes from. PyPI and the registry check the signature. The job that publishes asks for the permission:

```yaml
    permissions:
      id-token: write     # OIDC. Used twice: PyPI trusted publishing, and mcp-publisher.
```

and logs in with `./mcp-publisher login github-oidc`. For PyPI, you register the workflow once as a Trusted Publisher. After that, no secret is stored on either side.

> **Predict first.** The organisation `tidewater` has forty repositories, and one of them publishes the server `io.github.tidewater/tides`. Now a job in another one, `old-website`, asks for the same permission and logs in to the registry. What may it publish?
>
> - **A.** Nothing, because no server belongs to that repository.
> - **B.** Any server of the organisation, including a new version of `tides`.
> - **C.** Only a server with the name `old-website`.

<details>
<summary>Check your prediction</summary>

**B.** From the token, the registry reads the *owner* of the repository, and it opens the whole namespace `io.github.tidewater/*`.

</details>

So the least guarded repository of an owner is a door to all of its servers. Look at who can push a workflow there. PyPI is stricter: it trusts one workflow file in one repository. No stored secret does not mean no risk.

> **Tip.** If a workflow that used to work fails with `invalid audience`, leave its permissions alone. The token names the registry for which it was made, and an old `mcp-publisher` asks for the wrong name. Install a newer one.

### The order of the steps

[`publish.yml`](codebox) is the workflow of our server. [`stamp_version.py`](codebox) reads it without running it, and prints its three jobs. Here they are without the steps that fetch code and tools:

```text
test, permissions {'contents': 'read'}
   3. Run the tests
build, permissions {'contents': 'read'}
   6. Check that the tag matches pyproject.toml
   7. Stamp the version from the tag
   8. Build the wheel and the sdist
   9. Hand over the package and server.json
publish, permissions {'id-token': 'write'}
  12. Validate server.json
  13. Publish to PyPI
  14. Authenticate to the MCP Registry
  15. Publish to the MCP Registry
```

Up to step 12 nothing is public, so a failure costs nothing. Step 13 cannot be taken back, so the checks come before it. The registry entry comes last, because the registry looks for the marker in the published package.

> **Watch out.** The example workflow in the registry's own [guide](https://modelcontextprotocol.io/registry/github-actions) has no `validate` step. A bad field then shows up when the package is already public and its entry is not. Put the check before the upload.

### One release, five version numbers

The tag, `pyproject.toml`, `app.py`, and two fields of `server.json` each carry a version, and they have to agree. Suppose that you push the tag `v0.2.1`, and `pyproject.toml` still says 0.2.0. `uv build` never looks at the tag. Step 6 compares the two:

```text
refs/tags/v0.2.1 against pyproject.toml 0.2.0: test fails, the job stops here
refs/tags/v0.2.0 against pyproject.toml 0.2.0: test passes
```

Step 7 writes the tag's version into both fields. The registry's guide shows an optional form that changes only the top one. The script tries both on our mistake, without step 6:

```text
both fields: version 0.2.1, packages[0].version 0.2.1, package uv build makes 0.2.0
    the two fields agree: True; the entry names the package that is built: False
top level only: version 0.2.1, packages[0].version 0.2.0, package uv build makes 0.2.0
    the two fields agree: False; the entry names the package that is built: True
```

Neither is right. The first entry names a package that was never built, and the second announces 0.2.1 and installs 0.2.0. So change `pyproject.toml` and the version in `app.py` (Section 9), renew `uv.lock`, commit, and only then set the tag.

<details>
<summary>Show steps 6 and 7 of the workflow</summary>

```yaml
      - name: Check that the tag matches pyproject.toml
        if: startsWith(github.ref, 'refs/tags/v')
        run: |
          test "${GITHUB_REF#refs/tags/v}" = "$(python3 -c 'import tomllib;print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')"
```

```yaml
      - name: Stamp the version from the tag
        if: startsWith(github.ref, 'refs/tags/v')
        run: |
          VERSION="${GITHUB_REF#refs/tags/v}"
          jq --arg v "$VERSION" '.version = $v | .packages[0].version = $v' \
            server.json > server.tmp && mv server.tmp server.json
```

The script repeats the two `jq` filters in Python:

```python
def stamp_both(entry: dict, v: str) -> dict:
    """jq: .version = $v | .packages[0].version = $v"""
    out = copy.deepcopy(entry)
    out["version"] = v
    out["packages"][0]["version"] = v
    return out


def stamp_top_level(entry: dict, v: str) -> dict:
    """jq: .version = $v"""
    out = copy.deepcopy(entry)
    out["version"] = v
    return out
```

</details>

**Why three jobs?** Each job runs on a fresh machine, and only the last may ask for a token. Tests run code from many strangers. In a job of their own, a malicious test dependency can neither ask for a token nor touch the package. The workflow also fixes what it runs: each action by its commit, because a label can move, and `mcp-publisher` by version and checksum. We checked the file with `actionlint`, a checker for workflows, but have not run it on GitHub.

## 7. MCPB bundles, for the desktop

Not every stranger has `uvx`. An **MCP Bundle** is one file that a desktop application installs with a double click. Inside, it is an ordinary ZIP archive.

![A .mcpb file read from top to bottom: the ZIP content with manifest.json, the only required file, and the server files; a rule where the ZIP ends; then, outside the archive, the optional signature block with a marker, a four-byte length, a PKCS number 7 signature and a closing marker. Side panels list the required fields of the manifest and five sources that give three different values for manifest_version.](diagrams/03-bundle-anatomy.svg)

*A signature, if there is one, stands behind the archive.*

The one required file is `manifest.json`. It needs `name`, `version`, `description`, `author`, `server`, and `manifest_version` for the format itself. `server` says what to start: a `type` (`python`, `node`, `binary` or `uv`), an `entry_point`, and an `mcp_config` with the command.

What a configuration file cannot offer is `user_config`. It lists the settings that the installer should ask for, such as an API key or a folder. `sensitive: true` asks the host to hide the input and store it safely. The answer goes wherever the manifest says `${user_config.api_key}`.

<details>
<summary>Show the minimal manifest from the MCPB repository</summary>

```json
{
  "manifest_version": "0.3",
  "name": "my-extension",
  "version": "1.0.0",
  "description": "A simple MCP extension",
  "author": { "name": "Extension Author" },
  "server": {
    "type": "node",
    "entry_point": "server/index.js",
    "mcp_config": {
      "command": "node",
      "args": ["${__dirname}/server/index.js"],
      "env": { "API_KEY": "${user_config.api_key}" }
    }
  },
  "user_config": {
    "api_key": {
      "type": "string",
      "title": "API Key",
      "description": "Your API key for authentication",
      "sensitive": true,
      "required": true
    }
  }
}
```

A setting is a `string`, `number`, `boolean`, `directory` or `file`. `${__dirname}` is the folder of the installed bundle.

</details>

The tool is called `mcpb`:

```bash lesson
mcpb init
mcpb pack .
mcpb sign my-extension.mcpb --self-signed
mcpb verify my-extension.mcpb
```

> **Good to know.** The format was once called DXT. Every schema from 0.1 to 0.4 still accepts `dxt_version` as an old name for `manifest_version`. Files used to end in `.dxt`. The tool now writes `.mcpb`, so use that ending.

<details>
<summary>Show how DXT became MCPB</summary>

| When | What happened |
|---|---|
| 2025-07-20 | `@anthropic-ai/dxt` 0.2.6, the last release under the old name |
| 2025-09-11 | `@anthropic-ai/mcpb` 1.0.0 on npm |
| 2025-11-21 | The [MCP blog](https://blog.modelcontextprotocol.io/posts/2025-11-20-adopting-mcpb/) announces the move from Anthropic to the MCP project |

</details>

### Sign first, then hash

A bundle can also have an entry in the registry, with the type `mcpb` and the address of the release file as `identifier`. The entry must carry `fileSha256`, a fingerprint of the file. The registry "does not validate this hash", says the Package Types page, and clients do, before they install.

A fingerprint of which file? In v2.1.2, `mcpb sign` leaves the archive as it is and appends a block: a marker, the length, the signature in a standard form (PKCS #7), and a closing marker. [`bundle_layout.py`](codebox) builds such a file, with a placeholder for the signature:

```text
== my-extension.mcpb, unsigned: 889 bytes ==
members: ['manifest.json', 'server/index.js']
fileSha256: 03fc6b414cd6db486616852c26354b0332dbb0c413ca7fe9c0800a71bdaa0052
matches ^[a-f0-9]{64}$: True

== the same file with a signature block appended: 980 bytes ==
first 889 bytes unchanged: True
Python's zipfile still lists: ['manifest.json', 'server/index.js']
fileSha256: 0037ddb20f6aafa37f7c33394276eb8a8531150a8d04b104cdab9fd5f0e681c8
same hash as the unsigned file: False
```

Python still opens the archive, and the file has a different hash. Compute it last, from the file that you release. Otherwise every client that checks refuses your honest bundle.

> **Watch out.** Test a signed bundle in the host before you release it. v2.1.2 does not note the appended bytes in the ZIP file, and a strict reader then refuses it. Users report "Invalid comment length" from Claude Desktop ([issue 278](https://github.com/modelcontextprotocol/mcpb/issues/278)).

And the signature? It shows that the holder of a certain key signed these bytes. With `--self-signed`, you issued the certificate yourself, so nobody vouches for you.

`mcpb verify` is no help in v2.1.2: it calls a library function that only throws "not yet implemented", and so it reports every bundle as not signed ([issue 277](https://github.com/modelcontextprotocol/mcpb/issues/277)). We read this in the source and did not run it. Whether an unsigned bundle may be installed is up to the host: Claude Desktop allows it by default, and an administrator can [require a signature](https://claude.com/docs/connectors/custom/desktop-extensions-admin).

> **Predict first.** Your entry is `io.github.<you>/notes`, with the right hash, and all your users install through a client that checks it. Now a thief takes over your GitHub account. What can still reach your users' machines?
>
> - **A.** Nothing, because a changed file no longer matches the hash.
> - **B.** Another file under the old version, because the release belongs to your account.
> - **C.** The thief's own file, through a new version of your entry.

<details>
<summary>Check your prediction</summary>

**C.** The thief can log in to the registry as you, and publish a new version with a new file and its correct hash. It reaches everybody who installs or updates after that. The hash does stop B, because the old entry cannot be changed. It ties an entry to a file, and neither of them to you.

</details>

### What each proof is worth

This is what the stranger can know:

| The stranger sees | It shows | It leaves open |
|---|---|---|
| A listing | The entry had the right form, and its publisher could log in for the namespace | Whether the server is safe, or works at all |
| A verified namespace | Control of an account or a domain at that moment | Who is behind it. A similar name can be somebody else |
| A marker in the package | Whoever released the package gave it this server name | What the code does |
| A matching hash | This is, byte for byte, the file that the entry means | Who made it, and whether it is any good |
| A signature on a bundle, if the host can check it | The holder of a key signed these bytes | Who the holder is, when the certificate is self-signed |

Every row is worth having. None is a review of the code.

## 8. Three places the sources disagree

**What `mcpb init` writes for `manifest_version`.** Five sources give three answers:

| Source | Value |
|---|---|
| `LATEST_MANIFEST_VERSION` in v2.1.2 | `0.4` |
| `DEFAULT_MANIFEST_VERSION` in v2.1.2 | `0.2` |
| `DEFAULT_MANIFEST_VERSION` on `main` | `0.3` |
| Head of `MANIFEST.md` | `Current version: 0.3` |
| `mcpb-manifest-latest.schema.json` | `const: "0.3"` |

The package on npm is v2.1.2, so `init` should give you `0.2`. We read that in the package and did not run it. Validation accepts 0.1 to 0.4, so **write the field yourself.**

**Whether `mcp_config` is optional for the type `uv`.** `MANIFEST.md` says so: "`mcp_config` is optional (host manages execution)". The schema for 0.4 requires it for every type. The tool checks against the schema, so **treat it as required**.

**Whether anybody is looking after the tool.** The last release is from 4 December 2025. After 22 April 2026, `main` received one change, a security policy on 13 December. Two options, `init --manifest-version` and `pack --manifest`, exist on `main` and not on npm. The repair for signed bundles waits there too, since 18 March 2026.

## 9. What the stateless revision changed here, which is nothing

Revision 2026-07-28 rebuilt how clients and servers talk. `server.json` and `manifest.json` say what to start or where to connect. How the two then speak is not their business: we searched all their schemas for a protocol version and found none. When you move a server to this revision, its entry needs new version numbers and nothing else, unless its address or transport changes too.

There is one bridge. The schema calls the entry's `version` the "Equivalent of Implementation.version in MCP specification", which is what a running server says about itself in `serverInfo`. [`stamp_version.py`](codebox) asks ours:

```text
serverInfo: name='system-info' version='0.2.0'
server.json: name='io.github.ajkumar-13/system-info' version='0.2.0'
```

The names differ on purpose. The versions should not, and the registry does not compare them. The Python software development kit (SDK) reports an empty one unless you pass it to `MCPServer`. [`app.py`](codebox) does, and one of the project's tests compares it with `pyproject.toml`.

> **Tip.** Pass `version` in any server that you publish. Then a stranger who reports a bug can say which release was running.

## 10. Make it run: the three scripts

The scripts need no arguments and no network. They run neither `mcp-publisher` nor `mcpb`, so they cannot replace the real validation.

- [`check_server_json.py`](codebox): Section 3.
- [`stamp_version.py`](codebox): Sections 6 and 9.
- [`bundle_layout.py`](codebox): Section 7.

## Case file: the clock museum that was listed twice

The museum below is invented, and so are both entries.

The Tickwell museum has 3,100 clocks and a public MCP server that answers questions about them. You look after it. Its entry is `io.github.tickwell-museum/clocks`. This morning a visitor writes that a marketplace shows the museum twice. Nobody in the office knows the second entry:

```json
{
  "name": "io.github.tickwellmuseum/clocks",
  "title": "Tickwell Clock Museum (official)",
  "description": "Ask questions about the museum's 3,100 clocks",
  "version": "1.0.0",
  "repository": {
    "url": "https://github.com/tickwell-museum/clocks-mcp",
    "source": "github"
  },
  "remotes": [
    { "type": "streamable-http", "url": "https://mcp.tickwell.example/mcp" }
  ]
}
```

The repository is yours. The address is yours too. Only a hyphen is missing.

> **Case question 1.** For which line did the publisher have to prove anything?
>
> - **A.** For `name`.
> - **B.** For `repository`, because it leads to your account.
> - **C.** For `remotes`, because the server there is yours.

<details>
<summary>Check your answer</summary>

**A.** Somebody controls the GitHub account `tickwellmuseum`, and that is all the registry asked. The other two lines are correct, and anybody could have copied them from your entry.

</details>

You try the second entry, and it gives the right answers. Of course it does: they come from your server. "Then no harm is done," says the director. "It is free advertising."

> **Case question 2.** What could the unknown publisher do tomorrow?
>
> - **A.** Nothing, because a published version cannot be changed.
> - **B.** Edit your entry, because both share an address.
> - **C.** Publish version 1.0.1, which leads to a server of their own.

<details>
<summary>Check your answer</summary>

**C.** Version 1.0.0 stays as it is, and a newer one may say something else. Whoever trusts that name is then led to a stranger's server. B is not possible, because your entry belongs to your namespace.

</details>

The director is convinced, and wants the entry gone today.

> **Case question 3.** What do you do?
>
> - **A.** Set the second entry to `deleted` with `mcp-publisher status`.
> - **B.** Report it to the registry, and publish your server under the museum's own domain.
> - **C.** Move your server to a new address, so that the second entry leads nowhere.

<details>
<summary>Check your answer</summary>

**B.** The moderation policy counts as spam "The same server being submitted multiple times under different names". The terms forbid entries that falsely imply "affiliation with or endorsement by a third party". The FAQ asks for an issue on GitHub whose title begins with "Abuse report: ". Under the name `example.tickwell/clocks`, your name and your address show the same domain, which the copy cannot claim. A needs a login for a namespace that is not yours. C cuts off your own visitors.

</details>

<details>
<summary>Close the case</summary>

The report goes out before lunch, and nobody can promise an answer. The new entry goes live, the old one is marked `deprecated` with a message that points to it, and the museum's website prints the exact name.

Who published the copy remains unknown. It may be a thief who is waiting, or an admirer who meant well. The registry can name an account, and an account is not a person.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Taking a listing for a review, or a hidden entry for a recall.
2. Trusting a passed schema check to mean that the registry will agree.
3. Uploading the package first and remembering the marker afterwards.
4. Moving one version number and forgetting the others.
5. Guarding the repository that publishes and forgetting its neighbours.
6. Hashing the bundle before it is signed.

## Further reading

- [MCP Registry documentation](https://modelcontextprotocol.io/registry/about): the rules in full.
- [*"Registry moderation policy"*](https://modelcontextprotocol.io/registry/moderation-policy): what is removed, and what is not.
- [`server.json` schema](https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json), version 2025-12-11: the source of the table in Section 3.
- [The MCP Registry repository](https://github.com/modelcontextprotocol/registry): the command reference, the change logs, and the code of the checks.
- [The MCPB repository](https://github.com/modelcontextprotocol/mcpb): `MANIFEST.md`, `CLI.md`, the schemas, and the examples.
- [*"Build a desktop extension with MCPB"*](https://claude.com/docs/connectors/building/mcpb): how Claude Desktop installs a bundle.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: what the scripts run on.

## What to read next

- **[Post 23 - Project 4: One server, every client](mcp-023):** once strangers can install the server, does it behave the same in every host?
- **[Post 19 - Security: the attacks the protocol does not stop](mcp-019):** what an installed server can do, however well its name was proved.
