"""Clock abstraction — provides current time and monotonic milliseconds.

Abstracted so tests can inject fake clocks.
"""

import time
from datetime import UTC, datetime


def now() -> datetime:
    """Current UTC datetime."""
    return datetime.now(UTC)


def monotonic_ms() -> int:
    """Monotonic clock in milliseconds."""
    return int(time.monotonic() * 1000)
