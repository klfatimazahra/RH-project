"""Dedicated real-time console logger writing flushed, secret-free lines to stdout."""

from __future__ import annotations

import sys
import time
import traceback


def unwrap_exception_group(exc: BaseException) -> list[dict[str, str]]:
    """Return every leaf exception instead of hiding it behind TaskGroup text."""
    children = getattr(exc, "exceptions", None)
    if children:
        result = []
        for child in children:
            result.extend(unwrap_exception_group(child))
        return result
    return [{"type": type(exc).__name__, "message": str(exc), "traceback": "".join(traceback.format_exception(exc))}]


def log_event(tag: str, message: str) -> None:
    """Print a timestamped, immediately flushed log line to stderr."""
    ts = time.strftime("%H:%M:%S")
    print(f"{ts} [{tag}] {message}", file=sys.stderr, flush=True)
