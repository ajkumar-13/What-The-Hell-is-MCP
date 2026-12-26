# 0003. The place of a host comes first

- Status: accepted
- Date: 2026-12-26

## Context

"It runs in my terminal, and the host shows nothing" usually has one of two reasons: the folder or the environment. No host promises a certain folder, and hosts pass on different parts of the environment.

## Decision

1. The first start is in an empty temporary folder, with the variables that the SDK passes on and those that the entry names.
2. Only if that fails, the same command runs in the user's folder with the whole environment.
3. If that works, one more start, or two, change only one of the two things. So the finding names the folder, the environment, or both.
4. The rest of the visit goes on in the place that works, so that the user sees the other findings, too.

## Consequences

- A server that fails can be started up to five times.
- A host that passes on more than the SDK does would have started some servers that we call `not-as-a-host`.
- A program is looked up only in the folders of PATH. Windows alone would also look in the current folder, which is not the folder of a host.
