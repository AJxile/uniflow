# Islem: Auth and Booking

Branch: `islem`, started from `Anas`. Tick a box when the task is done **and tested**.

## 1. Auth service, port 8001

Done and tested:

- [x] Sign up, with passwords hashed (Argon2id)
- [x] Login with a JWT
- [x] Roles: student, professor, admin
- [x] Profile, and user management for administrators
- [x] UserRegistered and UserUpdated through the outbox

## 2. Booking service, port 8002

Done and tested:

- [x] Rooms: list, filter, free times, admin management
- [x] Book, list and cancel
- [x] No double booking, including ten people at the same moment
- [x] BookingCreated, BookingCancelled and BookingRejected through the outbox
- [x] Room requests from the Event service (`booking-commands`)

## 3. Later

- [ ] Login and room calendar screens (the team hasn't decided who sets up the React app)
- [ ] Load test: many bookings at the same moment, through the gateway
- [ ] Try the event-room flow with Tesnim's Event service

## To agree with the team

- Everyone: token format and role names, in [auth-service.md](../architecture/auth-service.md)
- Tesnim: topic and command names, in [booking-service.md](../architecture/booking-service.md)
- Anas: `GET /api/rooms` gives the room list his overall utilization figure needs
