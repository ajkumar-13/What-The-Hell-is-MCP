# Architecture

![The module cli takes the command and asks config for the server. visit connects twice through wire, which writes a tape, and wire starts programs through proc. checks reads the tape and makes findings. card writes and compares cards.](diagrams/architecture.svg)

| Module | Its job |
|---|---|
| `config.py` | from a command, an address or a host's file to a server that can be visited |
| `proc.py` | starts a program where a host would, and ends everything that it has started |
| `wire.py` | the transports for stdio and HTTP, with a tape that holds every raw answer and every stray line |
| `visit.py` | the order of a visit: connect, read the lists, make the one call, compare, look for strangers |
| `checks.py` | the 24 rules, and every check that needs no connection |
| `card.py` | the card: write, read, compare |
| `secret.py` | knows the secrets of this visit and the usual ways to spell them, and hides them |
| `cli.py` | the commands, the output, the exit codes, the interrupts |

## A visit, step by step

1. `config.py` reads the entry. A mistake in it can be a finding already.
2. The program starts in an empty folder with a small environment. If it does not answer, it is started again in the user's folder with the whole environment, and then with only one of the two.
3. The client of the SDK connects. It asks `server/discover`. If that brings no result, it falls back to `initialize`, and the finding is `old-revision`.
4. Tools, resources, templates and prompts are read page by page. A list that is not declared is asked for as well, because a list that nobody announced is a finding, and so is a server that crashes at the question. No tool is called.
5. With `--call`, the one tool is called, and its answer is read.
6. The input of the program is closed. It has three seconds to end.
7. The server is visited once more, and the lists are compared. After `--call`, this step is left out.
8. A server on this computer gets two more requests: one from a foreign origin, and one through the network address of the computer.

## The tape

The client of the SDK gets each message only after the tape has it. The tape holds the raw answers by method, answers that fit no request, requests of the server's own, lines of stdout that are no message, the end of stderr, the statuses of HTTP, and the exit code.

The tape holds the true answers, and the rules work on them. `secret.py` replaces the secrets where something is written: in the whole report at the end of a visit, and in each piece of evidence before it is cut. So the output, the JSON and a card follow one rule, and hiding cannot make a finding.

If the visit did not see every list to its end, there is at least one BROKEN finding, and no card. Nothing seen must not read as nothing wrong.

## The levels

| Level | Meaning | Exit code |
|---|---|---|
| BROKEN | a host cannot use this, or some clients cannot | 1 |
| CONFUSING | it works, and a person or a model will be misled | 0, or 1 with `--strict` |
| NOTE | good to know | 0 |

A visit that cannot be made as asked (a wrong option, a file that cannot be read, a login that is missing, an interrupt) ends with 2.

## Numbers that were chosen

| Number | Value | Why |
|---|---|---|
| `GRACE` | 3 seconds | the client of the SDK waits two before it kills, and a slow computer should not make a finding |
| `MAX_PAGES` | 100 | no list for a model has a hundred pages |
| `MAX_ITEMS` | 10,000 definitions | in one list; more are an `endless-list`, and the rest is not examined |
| `MAX_BYTES` | 32 MB | for one connection; a model could not read a hundredth of it |
| `MAX_STRAYS` | 40 lines | three are shown, and the rest are only counted |
| `MAX_ERRORS` | 60,000 bytes | the end of stderr; six lines are shown |
| `MAX_WORDS` | 600 | words and spaces between the first and the last change of a text; a longer part is shown as a whole, old and new |
| `PATIENCE` | 10 seconds | for one comparison of cards; after that, changed texts are shown as a whole |
| `SHORTEST` | 4 characters | hiding every "1" would spoil the report |
| `SHORTEST_LINE` | 8 characters | one line of a secret with several lines; a shorter one may be a common word |
| `LONGEST` | 1,000,000 characters | a longer text is hidden as a whole if a secret is known, because the search would take long |
| the request from a foreign origin | 5 seconds in all | a refusal that drips in byte by byte must not hold up the visit |
| `--timeout` | 30 seconds | for the start, each list with its examination, and the call; the client waits ten for `server/discover` before it falls back, and some servers start slowly |
