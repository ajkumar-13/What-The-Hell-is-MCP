# 0004. Only rules that need no guess

- Status: accepted
- Date: 2026-12-26

## Context

A check-up that cries wolf is switched off after a week.

## Decision

There are 24 codes. Each one can be told from what the server sent. These rules were considered and left out:

| Left out | Why |
|---|---|
| text that gives the model orders, such as "call this tool first" | a good description may say the same; `show` prints every text and every schema uncut, so that a person can judge |
| a range or a unit that stands only in the text | "from 1 to 8" can be a range, an example or a date |
| a failure that is returned as a normal answer | the word "error" can be the right answer |
| a very long description | nobody can say where "too long" begins; `show` prints the size |
| a file name or a path in a description | often on purpose |
| the empty version of a server | the SDK sends it for every server that names none, and no host is known to mind |

Some of the 24 are careful on purpose:

- `vague-parameter` stays quiet if the description of the tool mentions the name of the parameter, and it does not ask for a type. A list of allowed values counts as an explanation. The rule also looks behind a local `$ref`, into lists and objects, and into the parts of `anyOf`, `oneOf` and `allOf`.
- `hidden-characters` is CONFUSING only for what no script needs: tag characters, changes of direction that override the text or are not closed, three or more invisible characters in a row, and one between two ASCII letters or digits. Every other invisible character is a NOTE that says where it stands, because Persian, Khmer and many emoji need such marks. A soft hyphen in a word is a NOTE, too: it is made for that place. We tried a list of scripts with their exceptions first, and it still accused correct servers.
- `opaque-answer` counts the address of an object only if it is the whole value. In the middle of a text, it can be a line of a log.

A rule may be sure of what it sees, and unsure whether it is a fault. Then the level is NOTE. JSON inside a string can be a document that somebody asked for, so the finding puts it as a question. A tool name with a space is against the advice of the specification, and most clients take it.

Not looked for, although it could be: an annotation that does not fit what the tool does, a schema that no value can satisfy, a parameter that is defined only inside a `$ref`, an `anyOf` or an `if` of the whole schema, a resource or a prompt that fails when it is read, notifications that nobody asked for, and everything about OAuth.

## Consequences

- No finding does not mean that a server is good.
- `--strict` can be used in a pipeline, because CONFUSING holds no guesses either.
