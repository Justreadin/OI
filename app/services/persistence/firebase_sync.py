
"""Legacy Firestore sync compatibility helpers.

Firestore is Vardinal's primary persistence backend.

This module no longer installs SQL-to-Firestore synchronization hooks.
Database access belongs in app.services.persistence repositories.

The serializer is retained temporarily for older integrations that
still depend on it.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any


def install(session_class: Any = None) -> None:
    """Compatibility no-op.

    Retained so older imports do not fail during the migration away
    from SQLAlchemy session hooks.
    """
    return None


def _serial(value: Any) -> Any:
    """Convert legacy values into Firestore-compatible primitives."""

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, Decimal):
        return float(value)

    return value
