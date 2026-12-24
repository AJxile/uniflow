from sqlalchemy.orm import Session

from app.models.notification import Notification


def process_event(db: Session, event: dict):
    event_type = event.get("event_type")
    data = event.get("data", {})

    event_id = data.get("id")
    event_title = data.get("title", "Untitled event")

    if not event_id:
        return

    messages = {
        "event.created": (
            "New campus event",
            f"A new event has been created: {event_title}"
        ),
        "event.updated": (
            "Campus event updated",
            f"The event has been updated: {event_title}"
        ),
        "event.deleted": (
            "Campus event cancelled",
            f"The event has been deleted: {event_title}"
        )
    }

    notification_content = messages.get(event_type)

    if notification_content is None:
        return

    title, message = notification_content

    notification = Notification(
        event_id=event_id,
        event_type=event_type,
        title=title,
        message=message
    )

    try:
        db.add(notification)
        db.commit()
    except Exception:
        db.rollback()
        raise