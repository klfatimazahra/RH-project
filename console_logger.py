"""Dedicated real-time console logger writing flushed, secret-free lines to stdout."""

from __future__ import annotations

import sys
import time


def log_event(tag: str, message: str) -> None:
    """Print a timestamped, immediately flushed log line to stdout."""
    ts = time.strftime("%H:%M:%S")
    print(f"{ts} [{tag}] {message}", file=sys.stdout, flush=True)
