from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EventCreate(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    description: str | None = None
    location: str = Field(min_length=2, max_length=150)
    start_time: datetime
    end_time: datetime

    @model_validator(mode="after")
    def validate_event_dates(self):
        if self.end_time <= self.start_time:
            raise ValueError("Event end_time must be later than start_time")
        return self


class EventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=150)
    description: str | None = None
    location: str | None = Field(default=None, min_length=2, max_length=150)
    start_time: datetime | None = None
    end_time: datetime | None = None

    @model_validator(mode="after")
    def validate_event_dates(self):
        if self.start_time is not None and self.end_time is not None:
            if self.end_time <= self.start_time:
                raise ValueError("Event end_time must be later than start_time")
        return self


class EventResponse(EventCreate):
    id: int
    model_config = ConfigDict(from_attributes=True)