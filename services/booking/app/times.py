"""Working out when a room is free. No database here, only times."""

from datetime import datetime

Slot = tuple[datetime, datetime]


def free_slots(start: datetime, end: datetime, busy: list[Slot]) -> list[Slot]:
    """The gaps between start and end that no busy slot covers."""
    free = []
    cursor = start
    for busy_start, busy_end in sorted(busy):
        if busy_start > cursor:
            free.append((cursor, min(busy_start, end)))
        cursor = max(cursor, busy_end)
        if cursor >= end:
            break
    if cursor < end:
        free.append((cursor, end))
    return free
