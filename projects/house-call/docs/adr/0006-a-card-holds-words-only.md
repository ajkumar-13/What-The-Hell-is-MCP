# 0006. A card holds words only, and no secret

- Status: accepted
- Date: 2026-12-26

## Context

People commit such files. And a server can repeat a key that it was given, in a description or in an error.

## Decision

- A card holds the definitions as they came, with a SHA-256 digest of each. It holds no command, no address, no header, no variable, and no date.
- One module (`secret.py`) knows the secrets of a visit. It takes them out where something is written, and the rules work on the true text. An earlier design hid them before the rules ran, and `[hidden]` in the place of a name became a finding.
- A secret is what stands in a secret place (a header from `--header-env`, the login and the query of an address, a `${VARIABLE}`), what has a secret name, or what looks like a key. `docs/SECURITY.md` has the whole list, and what is not hidden.
- The promise is narrow: a help against accidents. A server that wants to can always spell a key in a way that nobody finds.
- `--card` replaces an older card and no other file. A card that was edited, or that has a kind of definition we do not know, is refused.
- There is no card if a list could not be read to its end.

## Consequences

- Two cards are equal if the words are equal. The code behind the words may be new, and no card can show that.
- The order of the definitions does not count in a comparison.
