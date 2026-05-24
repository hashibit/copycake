"""ID generation — ULID-based unique IDs for all domain entities."""

from ulid import ULID


def new_id() -> str:
    """Generate a new ULID string."""
    return str(ULID())
