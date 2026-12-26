"""Keep untrusted text inside the Markdown that this server writes.

Posts 13 and 14. Table names, statements, and error messages can all carry text
that somebody else chose, and a reader's program may render the page.
"""

from __future__ import annotations

import re


def one_line(value: object) -> str:
    """The value on one line. A character that does not print becomes its code."""
    return "".join(
        c if c.isprintable() else c.encode("unicode_escape").decode() for c in str(value)
    )


def code_span(text: str) -> str:
    """The text as inline code that no backtick inside it can end.

    Markdown closes inline code only at a run of backticks exactly as long as
    the opening one, so the fence is longer than any run in the text.
    """
    if not text:
        return ""
    longest = max((len(run) for run in re.findall("`+", text)), default=0)
    if not longest:
        return f"`{text}`"
    fence = "`" * (longest + 1)
    return f"{fence} {text} {fence}"
