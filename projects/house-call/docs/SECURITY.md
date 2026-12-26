# Security notes

**house-call is no sandbox.** To visit a server over stdio, it starts the program that you name, with your rights. That program can read your files, use the network, and do harm before it has sent its first message. An empty folder and a small environment imitate a host. They hold nobody back. Visit a server that you do not trust in a container or a virtual machine.

**No finding is no seal of approval.** house-call sees what a server shows, and not what its code does.

## What it takes care of

A server is a stranger, and everything that it sends may be made to harm the reader or the program:

- **Your terminal.** Control characters are written out, such as `\x1b`, in every text that a server can choose, and so are invisible characters that no script needs. A single joiner or mark that a language may need stays in the text, and a NOTE says where it stands.
- **Memory and time.** One connection may bring 32 MB, and a list 100 pages and 10,000 definitions. The start, each list with its examination, and the call have a limit in seconds (`--timeout`). A packed HTTP answer is not unpacked.
- **The network.** A `$ref` to a web address is reported and never fetched. Redirects are followed only on the same origin, by the client of the SDK.
- **Your tools.** No tool is called that you did not name with `--call`. A question of the server (`input_required`) is shown and not answered.
- **Your files.** `--card` replaces an older card and no other file.
- **Your processes.** Everything that was started is ended at the end, also after an interrupt.

## Secrets

house-call hides the secrets that it knows. **This is a help against accidents, not against a hostile server.** A server that has a secret can always write it in a way that nobody finds, and it can send it anywhere without telling you.

`--header-env` takes the name of a variable and not a value, because a command line stays in the history of the shell.

**What counts as a secret:**

- a header from `--header-env`;
- the user, the password and the query values of an address;
- each value that a `${VARIABLE}` brings into a host's file, also into `args`;
- a variable or a header that a host's file sets, if its name looks secret (it holds KEY, TOKEN, SECRET, PASS, CREDENTIAL, AUTH, COOKIE or PWD), or if its value looks like a key: twelve characters or more, with letters and digits;
- if the visit goes on with the environment of your terminal: each variable that a host would not have passed on, if its name looks secret or if the server's error had named it, and the login in each address among the others.

**What is done:** `[hidden]` takes its place in the output, in the JSON, in a card and in an error. It is found as it stands, as a number, with the escapes of JSON and Python, with the percent signs of an address, and in Base64 as a Basic login has it. Each line of a secret with several lines is hidden too, from eight characters on. If any secret is known, a single text of more than a million characters is hidden as a whole.

The rules read the true text, so hiding cannot make a finding. It happens before a text is cut, so half a key cannot slip through.

**These are not hidden:**

- anything with fewer than four characters, and `true`, `false`, `none` and `null`;
- a variable with a harmless name whose value does not look like a key;
- a value that stands in the command itself, or as plain text in the `args` of an entry;
- the path of an address, even if it holds a key;
- a secret that the server has from somewhere else, such as a file;
- a secret that the server has changed, for example turned around or cut into two texts.

If a server does not start in the place of a host, it is started again **with your whole environment**. That is the test, and it hands over every variable of your terminal. If you do not want that, start house-call from a terminal without secrets.

## Requests to other addresses

Two short requests go out in addition to the visit, and only for a server on this computer: one with a foreign `Origin` header, and one to the address that this computer has in its network. The second carries none of your headers, because another program may be listening there.

## What it does not hold against

- **A program that wants to stay.** On Linux and macOS, a program that starts a session of its own is not ended. On Windows, a task that a service starts for the server is not ours.
- **A regular expression made to be slow.** With `--call`, the answer is compared with the server's own output schema. A pattern in that schema can keep the comparison busy for a very long time, and neither `--timeout` nor an interrupt reaches into it.
- **A server that behaves during a visit.** It can recognise a check-up, for example by the foreign origin, and show another face.

## Dependencies

One at run time: `mcp`, pinned exactly, with what it needs. The versions are pinned with hashes in `uv.lock`, and `uv sync --frozen` uses them. **`uv tool install .` does not read that file.** It takes the pinned `mcp`, and the newest versions of the rest that fit. If you want exactly the versions that were audited, use `uv sync --frozen` and `uv run`.

An audit with `pip-audit` on 2026-12-26 found no known vulnerability in the pinned packages, those of the tests included.
