# 0001. The client of the SDK, with a tape on the wire

- Status: accepted
- Date: 2026-12-26

## Context

A check-up has to see what a host sees, and also what a host hides. The client of the SDK skips a line that is no message and writes it to a log. If one definition in a list is wrong, it raises one exception for the whole list.

| Way | Why not |
|---|---|
| only the client of the SDK | the faulty line and the faulty definition are gone before we can show them |
| a client of our own | it would find faults that no host has, and miss some that the real client has |

## Decision

The visit goes through the client of the SDK. Between it and the server lies a transport of our own, which writes every raw line and every raw answer on a tape. The checks read the tape. What the client raised is evidence as well.

A message that a strict reader would lose (a mark in front, several lines, something else on the line) is saved and handed on, so that one fault does not hide all others.

## Consequences

- The version of the SDK is pinned exactly, because another one may accept or refuse other things.
- A finding can be stricter than the host that you use. The sentence "why it matters" says who is hurt.
