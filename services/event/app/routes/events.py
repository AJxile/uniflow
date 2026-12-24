from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from app.database import get_db
from app.models.event import EventCreate, EventUpdate, EventResponse
from app.models.event_model import Event
from app.services.kafka_producer import publish_event

router = APIRouter(
    prefix="/events",
    tags=["Events"]
)
def commit_or_rollback(db:Session):
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="A database error occurred."
        )

@router.post(
    "/",
    response_model=EventResponse,
    status_code=status.HTTP_201_CREATED
)
def create_event(
    event_data: EventCreate,
    db: Session = Depends(get_db)
):
    new_event = Event(**event_data.model_dump())

    db.add(new_event)
    commit_or_rollback(db)
    db.refresh(new_event)

    publish_event(
        "event.created",
        EventResponse.model_validate(new_event).model_dump(mode="json")
    )

    return new_event


@router.get("/", response_model=list[EventResponse])
def get_events(db: Session = Depends(get_db)):
    return db.query(Event).order_by(Event.id).all()


@router.get("/{event_id}", response_model=EventResponse)
def get_event(event_id: int, db: Session = Depends(get_db)):
    event = db.query(Event).filter(Event.id == event_id).first()

    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found"
        )

    return event


@router.patch("/{event_id}", response_model=EventResponse)
def update_event(
    event_id: int,
    event_data: EventUpdate,
    db: Session = Depends(get_db)
):
    event = db.query(Event).filter(Event.id == event_id).first()

    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found"
        )

    update_data = event_data.model_dump(exclude_unset=True)

    start_time = update_data.get("start_time", event.start_time)
    end_time = update_data.get("end_time", event.end_time)

    if start_time is None or end_time is None or end_time <= start_time:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Event end_time must be later than start_time"
        )

    for field, value in update_data.items():
        setattr(event, field, value)

    commit_or_rollback(db)
    db.refresh(event)

    publish_event(
        "event.updated",
        EventResponse.model_validate(event).model_dump(mode="json")
    )

    return event


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(event_id: int, db: Session = Depends(get_db)):
    event = db.query(Event).filter(Event.id == event_id).first()

    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found"
        )

    deleted_event = {
        "id": event.id,
        "title": event.title,
        "location": event.location
    }

    db.delete(event)
    commit_or_rollback(db)

    publish_event(
        "event.deleted",
        deleted_event
    )