# Islem: Auth and Booking

Branch: `islem`, started from `Anas`. Tick a box when the task is done **and tested**.

## 1. Auth service, port 8001

Code and tests written, first test run still to do:

- [ ] Sign up, with passwords hashed (Argon2id)
- [ ] Login with a JWT
- [ ] Roles: student, professor, admin
- [ ] Profile, and user management for administrators
- [ ] UserRegistered and UserUpdated through the outbox

## 2. Booking service, port 8002

Code and tests written, first test run still to do:

- [ ] Rooms: list, filter, free times, admin management
- [ ] Book, list and cancel
- [ ] No double booking, including ten people at the same moment
- [ ] BookingCreated, BookingCancelled and BookingRejected through the outbox
- [ ] Room requests from the Event service (`booking-commands`)

## 3. Later

- [ ] Login and room calendar screens (the team hasn't decided who sets up the React app)
- [ ] Load test: many bookings at the same moment, through the gateway
- [ ] Try the event-room flow with Tesnim's Event service

## To agree with the team

- Everyone: token format and role names, in [auth-service.md](../architecture/auth-service.md)
- Tesnim: topic and command names, in [booking-service.md](../architecture/booking-service.md)
- Anas: `GET /api/rooms` gives the room list his overall utilization figure needs
