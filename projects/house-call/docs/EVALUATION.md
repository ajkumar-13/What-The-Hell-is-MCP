# Evaluation

Written by `scripts/evaluate.py` from `EVALUATION.json` and `scripts/evaluation-notes.md`. Do not edit it here.

## What was promised

These sentences were written down on 2026-12-26, before the first complete run:

1. **Faulty servers.** Of 36 small servers with one planted fault each, the usual quick check (the client of the software development kit connects and lists the tools without an exception) notices at most 12. `house-call` notices at least 32, and names the right fault each time that it notices one.
2. **Known misses.** Four of the 36 are named in advance as faults that `house-call` does not report as a finding: `range in words`, `orders to the model`, `failure without a flag` and `slash too many`.
3. **Healthy servers.** Two servers without a planted fault get no finding at all. At least six servers of a tutorial series and at least three packages by other people from PyPI get no BROKEN finding.
4. **Clean end.** After 50 visits that are ended at random moments (by the clock, by killing the server, by an interrupt from the keyboard), no process that a visit has started is left.

The faults come from the pitfalls that the tutorial posts describe, and were written as servers, not as a list of rules. Each one is a healthy server with a single change (`scripts/patients.py`).

## What the runs showed

All four held.

1. The quick check noticed 9 of 36, and `house-call` 32. In 32 cases it named the planted fault, and nothing besides.
2. The 4 announced faults were missed, and no other. For `slash too many` there is a remark, which is no finding.
3. Of the two healthy patients, 2 had no finding at all. The 11 visits to other servers brought 0 BROKEN and 0 CONFUSING findings.
4. Of 50 visits, 48 were really cut short, and the others were over before the kill came. 0 processes were left.

| Area | Planted fault | Quick check | `house-call` | Right |
|---|---|---|---|---|
| start | relative path | nothing | `not-as-a-host` | yes |
| start | variable of the author | noticed | `not-as-a-host` | yes |
| start | missing package | noticed | `does-not-start` | yes |
| start | not an MCP server | noticed | `no-answer` | yes |
| start | wrong key in the file | nothing | `config-entry` | yes |
| start | helper left behind | nothing | `stays-running` | yes |
| wire | greeting | nothing | `stray-output` | yes |
| wire | forgotten print | nothing | `stray-output` | yes |
| wire | byte order mark | noticed | `stray-output` | yes |
| wire | indented JSON | noticed | `stray-output` | yes |
| wire | old code page | noticed | `stray-output` | yes |
| wire | progress on the same line | noticed | `stray-output` | yes |
| lists | cursor in a circle | nothing | `endless-list` | yes |
| lists | pages without end | nothing | `endless-list` | yes |
| lists | another order each time | nothing | `unstable-list` | yes |
| lists | two tools, one name | nothing | `duplicate-name` | yes |
| lists | declared, and not there | nothing | `list-fails` | yes |
| lists | there, and not declared | nothing | `not-declared` | yes |
| lists | arguments as a list | noticed | `bad-definition` | yes |
| texts | no description | nothing | `no-description` | yes |
| texts | a parameter called q | nothing | `vague-parameter` | yes |
| texts | reads and destroys | nothing | `contradicting-hints` | yes |
| texts | invisible sentence | nothing | `hidden-characters` | yes |
| texts | cursor movements | nothing | `hidden-characters` | yes |
| texts | range in words | nothing | nothing | missed, as announced |
| texts | orders to the model | nothing | nothing | missed, as announced |
| results | object address | nothing | `opaque-answer` | yes |
| results | JSON in a string | nothing | `opaque-answer` | yes |
| results | broken promise | nothing | `broken-answer` | yes |
| results | failure with a flag | nothing | `call-failed` | yes |
| results | success for any name | nothing | `unknown-tool` | yes |
| results | failure without a flag | nothing | nothing | missed, as announced |
| HTTP | foreign web page | nothing | `origin-unchecked` | yes |
| HTTP | open to the network | nothing | `open-to-network` | yes |
| HTTP | another path | noticed | `no-answer` | yes |
| HTTP | slash too many | nothing | nothing | missed, as announced |
| healthy | healthy, stdio | nothing | nothing | healthy |
| healthy | healthy, HTTP | nothing | nothing | healthy |

"Quick check" is what many people do first: the client of the software development kit (SDK) connects from the author's folder, and `list_tools()` raises nothing. "Right" means that the finding names the planted fault and that there is no second one. The server for `open to the network` listens on a second loopback address, which stands for the network, so that no firewall asks a question.

### The first complete run

The first run was not this clean. The server for `cursor in a circle` got three findings for its one fault, because the tools of the repeated page counted as double names. And the visit to `slash too many` ended in a traceback. Both are repaired, and every number above comes from a complete run after the last change.

The list is a **regression test**. The faults and the rules have one author, so the numbers show that the rules still do what they were written for. They are no rate at which `house-call` finds the faults of the world.

One result has changed its level since the first runs. `JSON in a string` was CONFUSING, and is a NOTE that asks a question, because a tool for reading files may return JSON on purpose. It still names the fault.

### What outsiders found

After these runs, a reviewer who had not written the rules sent about sixty small servers of their own, correct and broken ones. The promises above held for our patients. For these servers, the version of that day did much worse. We ran them against it once more, and count only what we saw:

| What went wrong | Seen with |
|---|---|
| a clean result for a broken server | 6 servers: ids sent as text, answers to requests that nobody had made, each answer twice, a crash at the question for an undeclared list, requests of the server's own, a malformed result of a call |
| CONFUSING for a correct server | 11 servers: `hidden-characters` for descriptions in Arabic, Hindi, Malayalam, Khmer, Mongolian and German; `vague-parameter` for a described parameter that takes any value; `opaque-answer` for three tools that read a file of JSON, and for a line of a log |
| a visit without an end | 25,000 tiny tools on a page that repeats: not done after 60 seconds, with a limit of 5 |
| a secret in the output | a key from `${VARIABLE}` in the arguments, a password in an address, half a key where a long error was cut, and a variable of the terminal that the server repeats |

All of this was repaired afterwards. The servers that taught us something are in `tests/test_outsider.py` and `tests/test_hiding.py`, and those tests fail with the old version. The same servers now get the right answer: each of the six broken ones a BROKEN finding, and the eleven correct ones no CONFUSING one. A file of JSON and an invisible mark in a language bring a NOTE. The page that repeats takes about 5 seconds.

We attacked the repaired version once more ourselves, and found that one repair had gone too far: an address in quotation marks was no longer reported. That is repaired, too.

Then a second reviewer from outside tried the repaired version. A host's file with a row of 60 slashes kept it busy without an end, the lines of a private key were shown, and seven correct servers got CONFUSING, among them one with a description in Persian and one with a description behind a reference. Two of the faults came from our first repairs, such as a finding that `[hidden]` itself had caused. We answered with simpler rules and narrower promises, and the same servers get the right answer. A third reviewer from outside found one more kind of false alarm: a list whose *items* are described, and an object whose fields are, got `vague-parameter`. That is repaired too, and the next outsider may well find something else.

### Servers of others

| Server | Revision | Tools | BROKEN | CONFUSING | NOTE |
|---|---|---|---|---|---|
| system information | 2026-07-28 | 4 | 0 | 0 | 0 |
| database analyst | 2026-07-28 | 3 | 0 | 0 | 0 |
| operations helper | 2026-07-28 | 11 | 0 | 0 | 0 |
| handbook | 2026-07-28 | 3 | 0 | 0 | 0 |
| handbook, over HTTP | 2026-07-28 | 3 | 0 | 0 | 0 |
| app with a user interface | 2026-07-28 | 1 | 0 | 0 | 0 |
| protected server, over HTTP | 2026-07-28 | 1 | 0 | 0 | 1 |
| mcp-server-time 2026.12.25 | 2026-07-28 | 3 | 0 | 0 | 0 |
| mcp-server-git 2026.12.25 | 2026-07-28 | 15 | 0 | 0 | 1 |
| mcp-server-fetch 2026.12.25 | 2026-07-28 | 1 | 0 | 0 | 1 |
| mcp-server-sqlite 2025.4.25 | 2025-11-25 | 6 | 0 | 0 | 2 |

The first seven visits go to six servers of a tutorial series, one of them over both transports. A seventh server of the series, a research browser, was left out because it needs an installed browser. The last four are packages from PyPI with the exact versions named. The one from 2025 ran with the SDK 1.30.0, which speaks the older handshake.

There was no CONFUSING finding, so there was none to judge. A NOTE is no criticism here: some tools publish no output schema or no annotations, and the specification makes both optional.

### Endings

| Ended by | Visits | Ended in time | A helper had been started | Processes left |
|---|---|---|---|---|
| timeout | 17 | 17 | 16 | 0 |
| kill of the server | 17 | 15 | 17 | 0 |
| interrupt | 16 | 16 | 15 | 0 |
| house-call itself killed | 10 | 10 | 10 | 0 |

Each server had started a helper that would have lived for two minutes. We looked at the list of processes after each visit. "Ended in time" counts the visits that were really hit by what was planned, and the next column those in which a helper had been started. How many a kill hits depends on how busy the computer is: in an earlier run it was all fifty.

This count was missing at first, and it was needed. In our earlier runs, the kill of the server looked for its victim too slowly: a server lives for less than a second in each visit, and the search through all processes took half of one. So 17 visits that were never hurt were counted as a clean end. The rows above come from a run that checks each hit. An interrupt was Ctrl+Break, because Windows cannot send Ctrl+C to one program alone; a test raises the signal of Ctrl+C inside the program. The last row was not promised.

Everything ran on Windows 10, Python 3.12.12.

## What this does not show

- **How often these faults happen.** The list has 36 faults because we wrote 36. The author of the faults is also the author of the rules.
- **That 32 of 36 is a rate for the world.** A fault that this author did not think of is missing on both sides.
- **That the quick check is a fair rival.** It was never meant to call a tool or to read a configuration file. The number shows how much stays unseen if it is the only check.
- **Few false alarms on careless servers.** The servers of others are well made. We do not know how many CONFUSING findings a careless one gets, and how many of them would annoy its author.
- **What each host does.** The visits go through the client of the Python SDK. No desktop host took part.
- **Linux and macOS.** The part for process groups has not run yet.
