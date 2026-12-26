# 0005. A server starts asleep, and ends with everything that it started

- Status: accepted
- Date: 2026-12-26

## Context

The transport of the SDK ends a server, too. On Windows it puts the process into a job object after it has started, so a helper that is started in the first moment can be outside. And it does not say whether something was still running.

## Decision

- On Windows, the process is created suspended, put into a job object, and then woken. Windows ends the job when its last handle is closed, also if house-call is killed.
- On Linux and macOS, it gets a session of its own, and the whole process group is killed.
- After the end of its input, a server has three seconds. If anything in the scope is still alive then, that is the finding `stays-running`, and everything is ended.
- An interrupt cancels the visit at the next waiting point. The cleaning up cannot be interrupted.

## Consequences

- On Linux and macOS, a program that starts a session for itself is not ended, and a killed house-call leaves the server behind.
- On Windows, a program that a service starts for the server, such as a scheduled task, does not belong to the job.
