# Changelog

All notable changes to this project are recorded here, in the form of [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow semantic versioning.

## [0.1.0] - 2026-12-26

The first version.

### Added

- The commands `visit`, `show` and `compare`.
- 24 rules in three levels, each with its evidence, a reason and what to do (ADR 0004).
- A start in the place of a host, and a second one in the user's folder that names the reason (ADR 0003).
- The visiting card, and a comparison word by word (ADR 0006).
- `scripts/patients.py` with 36 planted faults, and `scripts/evaluate.py`.

### Fixed before the release

- A server that gave the same cursor again and again got three findings. The tools of the repeated page counted as double names.
- A redirect on a local address ended in a traceback, because the body of the redirected request had not been read.
- A parameter `q` counted as explained if the description had any word that begins with q.
- A server that writes 40 MB without a line end was read so slowly that it ran into the time limit, and the finding named the wrong fault.
- A server that was cut off in the middle of an answer was also accused of not ending.
- An introduction with a wrong type inside ended as "does not answer", with an error of ours as the evidence.
- A key at the end of a long line could be cut in half, and the first half was printed.
- With Python 3.11 on Windows, a command such as `npx` was not found, because only later versions try the endings of a whole path.
- The evaluation killed house-call itself where it was meant to kill the server. After the repair of that, its kill came too late every time, and nobody noticed until each hit was counted.

An independent review with its own servers found the rest:

- Secrets were shown: a value that `${VARIABLE}` brings into the arguments, half a key where the error output was cut, a decoded or JSON-escaped form, the login of an address, and a variable of the terminal that the server repeats. All of them are hidden.
- `--timeout` did not bound a visit. Doubles were removed in quadratic time, and an interrupt was not heard meanwhile. A list ends at 10,000 definitions, and checks have a limit.
- The comparison of two repetitive texts could take minutes.
- A clean result for servers that answer with a wrong id, twice, or with a malformed result, that send requests of their own, or that crash when they are asked for a list they have not declared.
- Wrong findings on correct servers: `hidden-characters` for Arabic, Hindi, Malayalam, Khmer, Mongolian and German, `vague-parameter` for a described parameter without a type, and `opaque-answer` for documents and logs. JSON inside a string is a NOTE.
- `show` printed only the size of the input schema.
- Comments and trailing commas in a host's file ended the visit, and so did a malformed address, with a traceback.
- A message that is nested too deeply was reported as no message.
- The tests failed in a folder with a letter such as "ü" in its name.

A second independent review found faults in those repairs:

- Comments in a host's file were removed by a regular expression, and a line of 60 slashes kept it busy without an end. A small scanner reads the file once.
- Secrets were still shown: the lines of a private key, a number, and some spellings with escapes and percent signs.
- Hiding came before the rules, so `[hidden]` in the place of a name was reported as a fault of the server. The rules read the true text.
- `hidden-characters` was CONFUSING for correct descriptions in Persian, Sorani and Khmer. It is CONFUSING only for what no script needs, and otherwise a NOTE.
- `vague-parameter` did not see a description behind a `$ref` or in an `anyOf`.
- A refusal that dripped in slowly held up the visit, `show` did not say that a list was incomplete, and `compare` accepted a card with an unknown kind of definition.

A third one, on the last version before the release:

- `vague-parameter` did not see a description of the items of a list or of the fields of an object, and counted a list of allowed values as no explanation.
- The message about a missing variable repeated what stood in its place in `--header-env`, which could be the key itself.
- Ctrl+C while the program was still loading ended in a traceback.
- With many secrets, a visit spent seconds on making its search pattern again and again.
