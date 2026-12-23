from datetime import UTC, datetime, timedelta

ROOM = {"room_id": "LAB-03", "name": "Computer Lab 03", "building": "Building A", "capacity": 30, "room_type": "laboratory"}


def at(hour, day=1):
    """A time tomorrow (or some days later), always in the future."""
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight + timedelta(days=day, hours=hour)


def times(start, end, **more):
    return {"start_time": at(start).isoformat(), "end_time": at(end).isoformat()} | more
