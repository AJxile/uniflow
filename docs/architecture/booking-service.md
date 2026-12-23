# Booking service

Owner: Islem. Port 8002, database `booking_db`. Rooms, availability and reservations.

## No double booking

PostgreSQL refuses two confirmed bookings of one room with overlapping times, using an
exclusion constraint (`ex_bookings_no_overlap`). So the rule holds whatever the program
does. The program also locks the room row first, so requests for one room take turns
instead of blocking each other. The loser gets `409`.

A booking that ends at 12:00 and one that starts at 12:00 don't overlap.

## Endpoints

Times need a time zone, for example `2026-12-10T10:00:00Z`.

| Endpoint | Who | What |
|---|---|---|
| `GET /api/rooms` | signed in | filters: `building`, `room_type`, `min_capacity`, `free_from` + `free_to` |
| `GET /api/rooms/{id}` | signed in | one room |
| `GET /api/rooms/{id}/availability?start=&end=` | signed in | busy and free times, 31 days at most |
| `POST /api/rooms`, `PATCH /api/rooms/{id}` | admin | add or change a room; `status: INACTIVE` stops new bookings |
| `POST /api/bookings` | signed in | book; `409` if taken |
| `GET /api/bookings/me` | signed in | your bookings |
| `GET /api/bookings` | admin | everyone's bookings |
| `DELETE /api/bookings/{id}` | owner or admin | cancel |

Room ids are readable, such as `LAB-03`, so Analytics can show them as they are.
A booking lasts 12 hours at most (`MAX_BOOKING_HOURS`).

## Messages sent (topic `campus.events`)

`BookingCreated`, `BookingCancelled`, `BookingRejected`, in Tesnim's envelope, through the
outbox. The Kafka key is the room id, so messages about one room stay in order.

```json
{"booking_id": "…", "room_id": "LAB-03", "user_id": "…",
 "start_time": "2026-12-10T10:00:00+00:00", "end_time": "2026-12-10T12:00:00+00:00",
 "status": "CONFIRMED", "campus_event_id": null}
```

`BookingRejected` has a `reason` and no `booking_id`. Its times are left out if they were impossible.

## Room for a campus event (for Tesnim)

The Event service sends a command to `booking-commands`, with the campus event id as key:

```json
{"event_id": "a new uuid", "event_type": "RoomReservationRequested",
 "occurred_at": "2026-12-07T09:30:00Z", "source": "event-service", "version": 1,
 "aggregate_id": "the campus event id", "correlation_id": "req-789",
 "payload": {"room_id": "LAB-03", "user_id": "the organizer",
             "start_time": "2026-12-10T10:00:00Z", "end_time": "2026-12-10T12:00:00Z"}}
```

Booking answers on `campus.events` with `BookingCreated` or `BookingRejected`. Both carry the
campus event id in `payload.campus_event_id` and the same `correlation_id`. To give the
room back, send `RoomReservationCancelled` with the same `aggregate_id` and an empty payload.

Repeated commands are handled once. Messages that can't be read go to `booking-commands.dlq`.
To move an event to another time, cancel first, then request again.

To confirm with Tesnim: the topic name (it comes from the design document, her Kafka draft
doesn't list it) and the two command names.
