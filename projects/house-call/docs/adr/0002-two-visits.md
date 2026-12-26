# 0002. Two visits, in two processes

- Status: accepted
- Date: 2026-12-26

## Context

A list should have the same order each time. The usual reason for another order is a set of names, and in Python the order of a set changes with each start of the program, not with each question.

| Way | Why not |
|---|---|
| ask twice in one connection | finds a list that is shuffled for each answer, and not the set |
| start the server ten times | slow, and every start is work that a stranger's program does on your computer |

## Decision

A second process, or a second connection for HTTP, is asked for the same lists, and the raw definitions are compared. A list that changes only sometimes can still pass.

After `--call` there is no second visit. The tool may have changed the list, and that would be a good reason.

## Consequences

- A healthy server is started twice. That also finds a server that cannot be started again.
