# 22 - Publishing: the registry, server.json, and MCPB bundles

> **TL;DR.** A Model Context Protocol (MCP) server nobody can install is a private script, and two mechanisms fix that: an entry in the MCP Registry described by a `server.json` file, and an MCP Bundle (MCPB) file a user can double-click. Both come with caveats large enough that this post leads with them: the registry is in preview, and its moderation policy says it does not remove servers with security vulnerabilities. The post prepares the first server of [post 05](../05-first-server/index.md) for publication with three offline scripts, shows every registry step as a command or a documented transcript without publishing anything, and dates the three places where the primary sources contradict each other.
>
> **Prerequisites:** [Post 21](../21-deploying/index.md).
> **Safe to skip?** Skip it if the reader can already write a `server.json` that passes `mcp-publisher validate`, publish it from GitHub Actions with no stored token, and say what a registry listing does not guarantee.
>
> **After reading, you will be able to:**
>
> - Write a `server.json` that validates against the current schema and matches the package metadata it points at.
> - Prove ownership of a namespace by GitHub identity, a DNS record, or a file on the publisher's own domain.
> - Automate publishing from continuous integration with GitHub OpenID Connect and no stored secret.
> - Say precisely what the registry promises a consumer, and what a listing does not prove.
> - Lay out an MCPB bundle and give a registry entry the `fileSha256` of the exact file users download.

![Four routes from one repository to a user's machine, each drawn as three boxes: a package plus a registry entry that the host runs with uvx; a remote deployment whose entry carries a URL; a .mcpb release asset with an optional entry carrying its hash; and, greyed, a git clone with a hand-edited configuration file. A dashed band behind the middle column marks what the registry stores, and three chips list its caveats: preview, minimal-to-no moderation, no unpublish.](diagrams/01-distribution-paths.svg)

*Four routes out of one repository. The dashed band is everything the registry stores: metadata about three of the routes, and the code of none of them.*

---

## 1. The question: what does it take for a stranger to install a server?

Everything up to here in the series ended the same way: clone the repository, run `uv sync`, paste an absolute path into a configuration file. That works, and it reaches nobody. The question this post answers is what it takes to make a server something a stranger can install, and what the registry actually promises that stranger. Four routes exist, and they are layers rather than alternatives.

| Route | What the user does | Who hosts the code |
|---|---|---|
| Clone and configure by hand | Reads the README, edits a JavaScript Object Notation (JSON) file | The git host |
| Package registry, plus a registry entry | The host resolves `uvx mcp-system-info` or similar | The Python Package Index (PyPI), npm, a container registry |
| Remote server | The host connects to a Uniform Resource Locator (URL) | The publisher |
| MCPB bundle | Double-clicks a `.mcpb` file | A GitHub or GitLab release |

The MCP Registry sits across the middle two and the last one, and the most useful thing to understand about it early is what it is not. Its About page says that it "focuses on namespace authentication and metadata hosting", and it leaves security scanning to the package registries upstream and the aggregators downstream. The code still lives on PyPI, npm, a container registry, or a release page. The registry is an index recording that a name maps to a package, and that the publisher proved ownership of both.

The second surprise is who it is for. The same page: "The MCP Registry is intended to be consumed primarily by downstream aggregators, such as MCP server marketplaces. … The MCP Registry is **not** intended to be directly consumed by host applications." Publishing there is publishing to a wholesale index, not to a shop front.

Every registry and bundle fact here was read from the primary sources on 2026-07-26 and re-checked on 2026-10-09; they are the first to re-check again.

## 2. Read this before relying on it

Two caveats, and neither is small.

**The registry is in preview, not generally available.** Every registry documentation page carried the same banner, verbatim:

> The MCP Registry is currently in preview. Breaking changes or data resets may occur before general availability.

The application programming interface (API) has been frozen at **v0.1 since 2025-10-24**, and the registry's README frames the freeze as a commitment to integrators: "For the next month or more, the API will remain stable with no breaking changes, allowing integrators to confidently implement support." The freeze is about the shape of the interface, not a promise that an entry survives.

**The moderation caveat is the headline.** The moderation policy opens cheerfully and then says the important part:

> The MCP Registry **does not** make guarantees about moderation, and consumers should assume minimal-to-no moderation.

It removes four kinds of thing: illegal content, malware, spam, and non-functioning servers. It explicitly does not remove these, quoted in full because the list is the caveat:

> * Low-quality or buggy servers
> * Servers with security vulnerabilities
> * Servers that do the same thing as other servers
> * Servers that provide or contain adult content

The second bullet is the one to sit with. Presence in the registry is not a security signal. It is a claim that somebody proved control of a namespace, and nothing more. The terms of service say the same thing in legal register: the registry is provided "as is" with no warranties, and "we highly recommend that you evaluate each MCP server and its suitability for your intended use case(s) before deciding whether to use it." [Post 19](../19-security/index.md) is the reason that sentence matters.

There is a corollary for publishers: **there is no unpublish.** The registry's frequently asked questions answer the question of whether a server can be removed with, verbatim, "Currently, no." What a publisher can change is a version's `status`, between `active`, `deprecated` and `deleted`, and the moderation policy says that even a server it removes keeps its metadata readable through the API, except in extreme cases such as unlawful metadata. Publishing is append-only, so nothing goes into a `server.json` that might need retracting.

## 3. `server.json`, field by field

The schema is dated, and the date is part of the URL:

```text
https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json
```

It is a JSON Schema draft-07 document, and `2025-12-11` was the current version on 2026-07-26, when probes for later dated schemas returned 404 (Not Found). Three fields are required at the top level: `name`, `description`, and `version`.

| Field | Required | Constraint worth knowing |
|---|---|---|
| `name` | yes | Reverse domain name with exactly one `/`, 3 to 200 characters |
| `description` | yes | 1 to **100** characters. This is the one that surprises people |
| `version` | yes | The server's own release version, not a range |
| `title` | no | A display name, up to 100 characters |
| `repository` | no | `url` and `source` required if present, plus optional `id` and `subfolder` |
| `packages` | no | Where the artifact lives. `registryType`, `identifier` and `transport` are each required |
| `remotes` | no | For a hosted server: a type, a URL, and optional template variables |

A hundred characters is short, about the length of this sentence. The description is a single clause naming what the server does; the prose belongs in the README.

Here is the real file for this series' own server, committed at [code/05-first-server/server.json](../../code/05-first-server/server.json), with the address of this series' GitHub repository, which appears twice, shortened to `<repository URL>`:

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
    "subfolder": "code/05-first-server"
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

Two details in there are load-bearing. `identifier` is the **package** name on PyPI, `mcp-system-info`, which is not the same string as the **server** name in the registry. And `subfolder` exists because this project lives inside a larger repository, which is common and often left out.

The published schema is not cached in this repository and nothing in this post fetches it, so `snippets/check_server_json.py` does the next best thing offline. It transcribes the constraints in the table above into a draft-07 schema of its own, validates the file against that transcription with the `jsonschema` library, and then makes the cross-checks no schema can make, against the project's `pyproject.toml` and README:

```text
== code/05-first-server/server.json against the transcribed constraints ==
$schema: https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json
name: io.github.ajkumar-13/system-info (32 characters)
description: 73 of at most 100 characters
errors: none

== the entry against the package it points at ==
ok   identifier equals the pyproject name: 'mcp-system-info'
ok   top-level version equals the pyproject version: '0.2.0'
ok   package version equals the pyproject version: '0.2.0'
ok   README is the package description on PyPI: 'README.md'
ok   mcp-name marker in the README equals name: 'io.github.ajkumar-13/system-info'
```

Passing a transcription is necessary, not sufficient: the real check is `mcp-publisher validate` in section 5, which reads the published schema and adds the registry's own semantic rules. The same script breaks two copies of the file to show what the schema layer catches:

```text
description of 106 characters:
  description (maxLength 100): <106 characters> is too long
name 'system-info':
  name (pattern): 'system-info' does not match '^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$'
```

One value deserves a note. `transport.type` accepts `stdio`, `streamable-http`, and `sse`. The third is still first-class in the registry schema, although the specification's Deprecated features page at revision 2026-07-28 lists the HyperText Transfer Protocol (HTTP) with Server-Sent Events (SSE) transport as deprecated, as it has been since revision 2025-03-26. The registry documentation carried no deprecation note on 2026-07-26; on 2026-10-09 its Remote Servers page called the SSE transport deprecated, published only for existing clients.

A last quotable from the schema itself, on the `Argument` type, because it explains why hosts are cautious about what they will run:

> Arguments construct command-line parameters that may contain user-provided input. This creates potential command injection risks… a malicious argument value like ';rm -rf ~/Development' could execute dangerous commands.

## 4. Namespaces, and proving ownership

The `name` field is a namespace plus a server name, and the publisher has to prove the namespace. Two families, as the Authentication page tabulates them:

| Authentication | Name format |
|---|---|
| GitHub | `io.github.username/*` or `io.github.orgname/*` |
| Domain | `com.example.*/*` |

GitHub is a login. Domain ownership is a public key the publisher posts, either as a Domain Name System (DNS) `TXT` record, in the form the Authentication page gives:

```text
example.com. IN TXT "v=MCPv1; k=ed25519; p=${PUBLIC_KEY}"
```

or as a file at `https://example.com/.well-known/mcp-registry-auth` containing only what is inside the quotes. The key is Ed25519 or ECDSA P-384 (the Elliptic Curve Digital Signature Algorithm on the P-384 curve), and the private key given to the login command is 64 hexadecimal characters for Ed25519 and 96 for P-384.

There is a **second, separate proof** that catches people out. Owning the namespace does not prove ownership of the package the entry points at, so each package type has its own marker:

| Type | Proof |
|---|---|
| npm | `"mcpName": "io.github.user/x"` in `package.json` |
| PyPI | `<!-- mcp-name: io.github.user/x -->` in the README |
| NuGet | the same comment in the README |
| Open Container Initiative (OCI) image | `LABEL io.modelcontextprotocol.server.name="…"` |
| MCPB | the URL must contain the string `mcp`, and `fileSha256` is required |

For a Python package the marker is a HyperText Markup Language (HTML) comment in the README, which `pyproject.toml` makes the package's description on PyPI and which PyPI's rendering hides. It is already in [code/05-first-server/README.md](../../code/05-first-server/README.md), directly under the heading, and the last check line of section 3 confirms that it names the same server as `server.json`. If the marker is missing, the quickstart's troubleshooting table gives the error as "Registry validation failed for package".

One gap has closed since 2026-07-26, when the public Package Types page omitted Cargo and Quay.io, which the repository's official-registry requirements document listed, and no ownership-verification method for Cargo was documented anywhere. Re-checked on 2026-10-09, the page covers Cargo with the same `mcp-name:` README marker, written as visible text because crates.io strips HTML comments; Quay.io is still missing from its container list.

## 5. Publishing with the CLI

![Five command boxes left to right, init, validate, login, publish and status. Below publish, two panels: namespace ownership, proved by a GitHub login, a DNS TXT record or a well-known file, and package ownership, proved by a marker inside the package. A lower track shows the same flow in continuous integration with only the id-token write permission and a login github-oidc line.](diagrams/02-publish-flow.svg)

*Five commands, and two independent ownership proofs at the moment of publishing. The second proof lives inside the package, not in the command-line tool.*

`mcp-publisher` is the registry's command-line interface (CLI), a single binary installed from a release archive or with `brew install mcp-publisher`. The command surface, as the repository's command reference documents it:

```bash
mcp-publisher init [-y]                      # write a server.json template
mcp-publisher validate [file]                # default ./server.json
mcp-publisher login <method> [...]
mcp-publisher publish [PATH]
mcp-publisher logout
mcp-publisher status --status <active|deprecated|deleted> [--message M] [--all-versions] <name> [version]
```

`validate` is the cheap one and the one people skip. On a bad file it names the field and says whether the problem is a schema error or a semantic one; the registry's command reference prints this run (its leading status symbol left out here):

```text
$ mcp-publisher validate custom-server.json
Validation failed with 2 issue(s):

1. [error] repository.url (schema)
   '' has invalid format 'uri'

2. [error] name (semantic)
   server name must be in format 'dns-namespace/name'
   Reference: invalid-server-name
```

Login has several methods. Interactive GitHub uses a device code and grants `io.github.{username}/*` and `io.github.{org}/*`. Domain login takes the private key matching the record the publisher posted:

```bash
mcp-publisher login github
mcp-publisher login dns  --domain=example.com --private-key=HEX_KEY
mcp-publisher login http --domain=example.com --private-key=HEX_KEY
mcp-publisher login github-oidc
```

Then `mcp-publisher publish`, and a search against `https://registry.modelcontextprotocol.io/v0.1/servers?search=...` to confirm the entry is listed.

**Deprecating a server** is the `status` command, and it is the only lever left afterwards:

```bash
mcp-publisher status --status deprecated --message "Please upgrade to 2.0.0" io.github.user/my-server 1.0.0
mcp-publisher status --status deprecated --all-versions --message "Project archived" io.github.user/my-server
```

Metadata is immutable per version. A publisher publishes a new version and never edits an old one.

## 6. Automating it, with no stored secret

The interesting part of the continuous integration (CI) story is that there is nothing to store. GitHub Actions can mint an OpenID Connect (OIDC) token for a job, and the registry validates it directly. The first server's workflow asks for one permission beyond reading the repository:

```yaml
    permissions:
      id-token: write     # OIDC. Used twice: PyPI trusted publishing, and mcp-publisher.
      contents: read
```

and logs in with one line:

```yaml
      - name: Authenticate to the MCP Registry
        run: ./mcp-publisher login github-oidc
```

OIDC grants the **repository owner's** namespace, which is why `io.github.ajkumar-13/*` works from a repository owned by that account with no configuration. The PyPI half needs a Trusted Publisher configured once on the PyPI project, which the workflow's header comment lists as its first prerequisite; after that, no token is stored on either side.

One mechanism is worth knowing before it bites. The audience claim is derived, not configured; the command reference says:

> The CLI derives the OIDC `aud` claim from `--registry` (scheme + host, e.g. `https://registry.modelcontextprotocol.io`) so tokens are bound to the specific deployment they were minted for.

The same page adds that publishers running an older `mcp-publisher` fail with `invalid audience` and need to upgrade; the fix is a newer `mcp-publisher`, not a change to the workflow's permissions.

The complete workflow lives at [code/05-first-server/.github/workflows/publish.yml](../../code/05-first-server/.github/workflows/publish.yml) and runs on a `v*` tag. `snippets/stamp_version.py` is a dry run of it: it uploads nothing and needs no runner, and starts by printing the steps in the order the file declares them:

```text
== publish.yml, steps in order ==
1. Check out the repository
2. Install uv
3. Install dependencies
4. Run the tests
5. Install mcp-publisher
6. Check that the tag matches pyproject.toml
7. Stamp the version from the tag
8. Validate server.json
9. Build the wheel and the sdist
10. Publish to PyPI
11. Authenticate to the MCP Registry
12. Publish to the MCP Registry
permissions: {'id-token': 'write', 'contents': 'read'}
```

The order is the design. Nothing before step 10 is public, and steps 4 to 8 are the checks, so a failing test, a mistagged commit or a malformed `server.json` stops the job with nothing public. Steps 9 and 10 put the package on PyPI, which never accepts the same version number twice. The registry entry comes last because the registry checks the published package for its ownership marker, which it can only do once the package exists.

Step 6 guards the one thing the stamping cannot fix, because `uv build` takes the package's version from `pyproject.toml` and never from the tag:

```yaml
      - name: Check that the tag matches pyproject.toml
        if: startsWith(github.ref, 'refs/tags/v')
        run: |
          test "${GITHUB_REF#refs/tags/v}" = "$(python3 -c 'import tomllib;print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')"
```

The dry run evaluates the same comparison for a pretend tag `v0.2.1` on a commit whose `pyproject.toml` still says 0.2.0, and for the matching tag:

```text
== the check step ==
refs/tags/v0.2.1 against pyproject.toml 0.2.0: test fails, the job stops here
refs/tags/v0.2.0 against pyproject.toml 0.2.0: test passes
```

Step 7 is where the versions are set:

```yaml
      - name: Stamp the version from the tag
        if: startsWith(github.ref, 'refs/tags/v')
        run: |
          VERSION="${GITHUB_REF#refs/tags/v}"
          jq --arg v "$VERSION" '.version = $v | .packages[0].version = $v' \
            server.json > server.tmp && mv server.tmp server.json
```

The registry's GitHub Actions page shows an optional step of the same kind whose filter is only `.version = $v`, with no check before it. To show what step 6 prevents, the dry run applies both filters to the mistagged commit's `server.json` in memory, as if the check were skipped, in Python because `jq` is not part of this repository:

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

and compares each result with the version `uv build` would actually put on the package:

```text
== stamping for refs/tags/v0.2.1, if the check were skipped ==
both fields: version 0.2.1, packages[0].version 0.2.1, package uv build makes 0.2.0
    the two fields agree: True; the entry names the package that is built: False
top level only: version 0.2.1, packages[0].version 0.2.0, package uv build makes 0.2.0
    the two fields agree: False; the entry names the package that is built: True
```

Neither line is right: one entry installs the wrong package, the other names a package the build never made. The tag, `pyproject.toml`, and both fields of `server.json` have to say the same thing: the stamp moves the two fields together, step 6 refuses a tag that disagrees with `pyproject.toml`, and so a release means bumping `pyproject.toml` in the commit before the tag is pushed.

## 7. MCPB bundles, for the desktop

The other distribution path is a single file a user double-clicks. Its format has been renamed once and has changed hands once, and both facts are still visible in the wild.

| When | What happened |
|---|---|
| 2025-07-20 | `@anthropic-ai/dxt` 0.2.6, the final release under the old name |
| 2025-08-21 | The rename commit, `dxt` to `mcpb` |
| 2025-09-11 | `@anthropic-ai/mcpb` 1.0.0 on npm |
| late November 2025 | The format, the command-line tool, and the reference implementation move from Anthropic to the `modelcontextprotocol` organization |
| 2025-12-04 | v2.1.2, still the latest published release on 2026-10-09 |

The compatibility story is precise and asymmetric. **`dxt_version` is still accepted** as an alias for `manifest_version`, in every schema version from 0.1 to 0.4, marked deprecated. **The `.dxt` file extension is not** honored anywhere in the tool; only `.mcpb` is. So an old manifest keeps working and an old filename does not.

![A .mcpb file read top to bottom: the ZIP content with manifest.json, the only required file, and the server files; a rule where the ZIP ends; then, outside the archive, the optional signature block of an MCPB_SIG_V1 marker, a four-byte length, a PKCS number 7 signature and an MCPB_SIG_END marker. Side panels list the manifest's required fields and five sources giving three different manifest_version values.](diagrams/03-bundle-anatomy.svg)

*A ZIP file with a manifest, plus an optional signature appended after the archive rather than inside it.*

The manifest is `manifest.json` at the bundle root, and it is the only required file. Five fields are required inside it: `name`, `version`, `description`, `author`, and `server`. The `server` object requires `type`, `entry_point`, and `mcp_config`, and `type` is one of `python`, `node`, `binary`, or `uv`. The minimal manifest in the repository's `MANIFEST.md`:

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

`user_config` is the reason the format exists. It declares the settings the installer should ask for, with types (`string`, `number`, `boolean`, `directory`, `file`), and `sensitive: true` asks the host to mask the input and store it securely. Values arrive back through `${user_config.KEY}` substitution in `args` and `env`, alongside `${__dirname}`, `${HOME}`, `${DOCUMENTS}`, and a handful of others.

The tool's workflow is four commands:

```bash
mcpb init
mcpb pack .
mcpb sign my-extension.mcpb --self-signed
mcpb verify my-extension.mcpb
```

Signing appends rather than embeds. A signed bundle is the original ZIP content, then a marker `MCPB_SIG_V1`, a four-byte little-endian length, a signature in Public-Key Cryptography Standards number 7 (PKCS #7) format encoded with the Distinguished Encoding Rules (DER), and a closing `MCPB_SIG_END`. `verify` reports whether a bundle is signed, self-signed, or unsigned, and prints `WARNING: This extension is self-signed` where that applies. What a desktop host does with that information at install time was not documented on any primary page, so a self-signed bundle should be assumed neither refused nor accepted.

A `.mcpb` can also be a registry package. `registryType: "mcpb"` is first-class, the `identifier` is a release asset URL that **MUST** contain the string `mcp`, a `fileSha256` is **required**, and hosting is restricted to github.com and gitlab.com releases. The registry does not check that hash; the Package Types page says clients do, before installation.

The `mcpb` tool is a Node.js package this repository does not install, so `snippets/bundle_layout.py` builds the layout by hand instead, with Python's `zipfile`: the minimal manifest above plus a one-line placeholder entry point, stored with fixed timestamps so the bytes are the same on every run. It checks the required fields, hashes the file, then appends a block in the signature layout with placeholder bytes where a real signature would go:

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

The archive's bytes are untouched and Python's ZIP reader still opens the file, which is what "appends rather than embeds" buys. The hash is not: signing changes the file, so `fileSha256` is computed over the signed file, the exact one attached to the release, never over the output of `mcpb pack`. The script's last lines show how weak the URL rule is in practice: a URL ending in `.mcpb` contains `mcp` by construction, so the rule only bites an asset uploaded under another extension.

```text
True: https://github.com/username/image-processor-mcp/releases/download/v1.0.0/image-processor.mcpb
False: https://github.com/username/images/releases/download/v1.0.0/images.zip
```

## 8. Three places the sources disagree

Three disagreements could not be settled from the primary sources as they stood on 2026-07-26, and a re-check on 2026-10-09 found all three unchanged: v2.1.2 was still the latest release on npm and on GitHub, and `main` had no commit after 2026-04-22.

**What `mcpb init` writes for `manifest_version`.** Five sources, three answers:

| Source | Value |
|---|---|
| `LATEST_MANIFEST_VERSION` at the published tag v2.1.2 | `0.4` |
| `DEFAULT_MANIFEST_VERSION` on `main` | `0.3` |
| `DEFAULT_MANIFEST_VERSION` at the published tag v2.1.2 | `0.2` |
| `MANIFEST.md` header | `Current version: 0.3` |
| `mcpb-manifest-latest.schema.json` | `const: "0.3"` |

The published command-line tool was v2.1.2, so what `npm install -g @anthropic-ai/mcpb` and `mcpb init` produced was most likely `0.2`. That was read out of the source at the tag and **not confirmed by running the tool**, so it is a reading rather than a measurement. Validation accepts 0.1 through 0.4 either way, which makes the practical answer easy: **set `manifest_version` explicitly** and never depend on the default.

**Whether `mcp_config` is optional for `server.type: "uv"`.** `MANIFEST.md` says it is optional, with the parenthetical "host manages execution". The v0.4 schema disagrees: `server` requires `type`, `entry_point`, and `mcp_config`, with no conditional on the type, and the repository's own `hello-world-uv` example supplies one. **The schema wins: treat `mcp_config` as required.** The prose is out of date.

**Whether the bundle tooling is being maintained.** The last published release was v2.1.2 from 2025-12-04. The `main` branch carried commits through 2026-04-22 and none after. So `clean`, `unpack`, `init --manifest-version`, and `pack --manifest` were real *on `main`*, not on npm, and `CLI.md` documented none of them. Budget for reading the source.

## 9. What the stateless revision changed here, which is nothing

Neither the registry nor the bundle format is affected by revision `2026-07-28`. The evidence is negative and checkable: searching `server.schema.json` for `protocolVersion`, `2026-07-28`, or `server/discover` returns no match, the registry's OpenAPI document contains no protocol version field, and no version of the MCPB manifest schema from 0.1 to 0.4 has one either.

The reason is structural. `server.json` and `manifest.json` are **static installation descriptors**, not wire artifacts. They answer "what does the host run, and where does it connect", never "how does it speak MCP". The only protocol-adjacent things `server.json` carries are transport type bindings and a `version` field that the schema itself comments as "Equivalent of Implementation.version in MCP specification": the server's own release version, which the server reports about itself in `_meta` under `io.modelcontextprotocol/serverInfo`, and not a protocol revision.

"Equivalent" is a promise the publisher has to keep by hand. The last lines of `snippets/stamp_version.py` connect an in-memory client to the first server under `mcp==2.3.0` and print what it says about itself:

```text
serverInfo: name='system-info' version=''
server.json: name='io.github.ajkumar-13/system-info' version='0.2.0'
```

The Python software development kit (SDK) reports an empty version unless the server passes one, and `code/05-first-server/src/system_info/app.py` creates `MCPServer("system-info", ...)` with none. The names differ by design (the registry name carries the namespace); the versions should not, and nothing checks that they agree.

A server migrating from the 2025-11-25 handshake to the stateless model therefore publishes the same `server.json`, apart from a version bump. The change is on the wire, after the host has resolved what to run or where to connect: every request carries the revision in `_meta`, and `server/discover` takes the place of `initialize`.

## 10. Make it run: the three scripts

The three scripts run from the series root with no arguments, each in under two seconds. The root environment pins `mcp[cli]==2.3.0`; nothing here fetches the schema, contacts the registry or PyPI, runs `mcp-publisher`, `mcpb` or `jq`, or needs a GitHub runner.

```bash
uv run python posts/22-publishing/snippets/check_server_json.py
uv run python posts/22-publishing/snippets/stamp_version.py
uv run python posts/22-publishing/snippets/bundle_layout.py
```

`check_server_json.py` prints the transcripts of section 3, `stamp_version.py` those of sections 6 and 9 (it imports the first server from `code/05-first-server/src` and connects to it in memory), and `bundle_layout.py` those of section 7. None of them changes a file. The real validation and the real publish need the network and accounts this post does not assume.

## 11. What can go wrong?

- **The description is too long.** A 106-character description fails the schema's `maxLength` of 100 at validation, before the registry is asked to publish anything; `check_server_json.py` prints `description (maxLength 100): <106 characters> is too long`. Cut it to one clause.
- **The name has no namespace.** `system-info` alone fails the name pattern; the registry wants `io.github.<owner>/system-info` or a domain namespace, and the documented `mcp-publisher validate` run shows the message for a malformed name, `server name must be in format 'dns-namespace/name'`.
- **The README marker is missing or names another server.** The publish fails with "Registry validation failed for package". The marker has to sit in the README that `pyproject.toml` declares, so that it reaches PyPI, and has to equal `name` exactly.
- **The tag and `pyproject.toml` disagree.** Tag `v0.2.1` on a commit whose `pyproject.toml` still says `0.2.0`, and step 6 of the first server's workflow fails its `test`; the dry run prints `test fails, the job stops here`. Nothing is public yet: bump `pyproject.toml`, commit, and tag again. Without that step the entry would advertise a package version the build never made.
- **Validation runs after the upload.** A workflow that uploads the package before validating `server.json` (the registry's GitHub Actions example has no validate step at all) fails on a bad field with the package already public and no registry entry for it. The first server's workflow validates at step 8, before the build.
- **The `fileSha256` is of the wrong file.** A hash taken before signing does not match the signed asset; `bundle_layout.py` prints two different hashes for the same bundle, and a client that checks the hash refuses the download.

## Common pitfalls

1. **Treating a registry listing as a safety signal.** The moderation policy does not remove low-quality servers, duplicates, adult content, or servers with security vulnerabilities; a listing proves namespace ownership and nothing else.
2. **Publishing something that may need retracting.** There is no unpublish: a version's status can change, and even a removed server's metadata normally stays readable through the API.
3. **Forgetting the second ownership proof.** Namespace ownership and package ownership are separate, and a Python package needs `<!-- mcp-name: … -->` in the README that PyPI shows.
4. **Moving one version and not the others.** The tag, `pyproject.toml`, `version` and `packages[].version` move together, or the entry and the package it installs drift apart.
5. **Relying on `mcpb init`'s default `manifest_version`.** The published tool, the repository's `main` branch, and the manifest prose disagreed about it; the field is written by hand.
6. **Shipping a `.dxt` filename.** The `dxt_version` key is still accepted as an alias, but the `.dxt` extension is not honored anywhere in the tool.

## Further reading

- Model Context Protocol, MCP Registry documentation: About, Quickstart, Authentication, Package Types, Remote Servers, GitHub Actions, Versioning, FAQ, and Terms of Service. The preview banner, the metadata-hosting scope, both ownership proofs, and the "Currently, no" on unpublishing. <https://modelcontextprotocol.io/registry/about>
- Model Context Protocol, *"Registry moderation policy"*. What is removed, and the list of what is not. <https://modelcontextprotocol.io/registry/moderation-policy>
- `server.json` schema, version `2025-12-11`, and the registry's OpenAPI document. The constraints of section 3. <https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json>
- The MCP Registry repository, for `docs/reference/cli/commands.md` (the full command surface and the OIDC audience note) and the official-registry requirements. <https://github.com/modelcontextprotocol/registry>
- The MCPB repository, for `MANIFEST.md`, `CLI.md`, `src/schemas/`, and `examples/`, with Anthropic's *"MCP Bundles"* installation documentation for how a desktop host installs a `.mcpb`. <https://github.com/modelcontextprotocol/mcpb>
- Model Context Protocol, *"Deprecated features"*, revision 2026-07-28. The HTTP with SSE transport, deprecated since 2025-03-26. <https://modelcontextprotocol.io/specification/2026-07-28/deprecated>
- MCP Python SDK, release 2.3.0. The build behind the `serverInfo` line of section 9. <https://github.com/modelcontextprotocol/python-sdk>

Full citations are in [REFERENCES.md](../../REFERENCES.md).

## What to read next

- **[Post 23 - Project 4: One server, every client](../23-multi-client/index.md):** once the server is installable, the next question is whether it behaves the same in every host that installs it.
- **[Post 19 - Security: the attacks the protocol does not stop](../19-security/index.md):** why a listing that proves only namespace ownership matters to the person who installs it.
