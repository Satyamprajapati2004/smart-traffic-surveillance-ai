from django.db import close_old_connections, connection


def refresh_connections() -> None:
    """close_old_connections() for worker threads. Skipped inside an open transaction (e.g. Django TestCase),
    where closing the connection would discard the surrounding transaction."""
    if not connection.in_atomic_block:
        close_old_connections()
