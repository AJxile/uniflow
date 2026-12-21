# Test results (Anas: Equipment, Analytics, gateway, monitoring)

Measured on 2026-12-21 on the development laptop (Windows 11, Docker Desktop, one
Kafka broker, everything on one machine). The numbers show behaviour, not what a
real server would do.

Both test scripts start a **separate copy of the stack** (`-p uniflow-tests`, no
ports opened), so they never touch your normal data, and delete it at the end.

## Unit and database tests

Run inside each service's Docker build, against a real PostgreSQL.

| Service | Tests | Result |
|---|---|---|
| Equipment | 30 | all pass |
| Analytics | 57 | all pass |

```bash
docker build --target test --output type=cacheonly --progress=plain services/equipment
docker build --target test --output type=cacheonly --progress=plain services/analytics
```

Includes ten people borrowing the last item at the same moment (exactly one gets it)
and ten clicks on "return" at the same moment (the stock goes back once).

## Failure tests

```bash
bash tests/fault-tolerance/run.sh
```

17 checks, **all pass**. A clean run takes about 7 minutes.

| # | What we break | What must happen | Result |
|---|---|---|---|
| 1 | Stop the Analytics consumer, borrow 5 items | Borrowing still works; Kafka keeps the 5 messages; after restart all 5 are counted | pass |
| 2 | Send one message 3 times, one that isn't JSON, one with the end before the start | Counted once; the 2 broken ones go to `campus.events.analytics.dlq` with the reason; consumer keeps running | pass |
| 3 | Stop Kafka, borrow 3 items | Borrowing still works; the 3 messages wait in the outbox; once Kafka is back they are sent and counted | pass |
| 4 | Stop PostgreSQL, send 3 events | The consumer waits and retries; nothing is lost; all 3 counted once the database is back | pass |
| 5 | 3,000 messages waiting, then start 1 or 3 consumers | All are counted with either | pass |

**Consumer speed (test 5):**

| Consumers | Time to read 3,000 messages | Speed |
|---|---|---|
| 1 | 17 s | about 176 per second |
| 3 | 29 s | about 103 per second |

What we learned:

- The first version saved each message on its own, about **10 per second**. Each
  save waits about 90 ms for this laptop's disk. Analytics now saves up to 200
  messages in one transaction, which made it about **17 times faster**. A savepoint
  per message keeps one bad message from undoing the others.
- Three consumers were not faster here, because every test message updates the same
  two counter rows (same day, same room), so they take turns. Kafka did share the
  work (one partition each). More consumers help when messages touch different rows
  or need more work each.

## Load test

```bash
bash tests/load/run.sh            # 50 users for 60 seconds
```

50 simulated users for 60 seconds through the gateway: 9 in 10 are students
(see equipment, see their loans, borrow then return), 1 in 10 are admins (statistics).

| Request | Count | Failed | Median | 95% under |
|---|---|---|---|---|
| `GET /api/equipment` | 714 | 0 | 12 ms | 1.2 s |
| `GET /api/loans/me` | 280 | 0 | 12 ms | 1.3 s |
| `POST /api/loans` (borrow) | 277 | 0 | 1.0 s | 4.3 s |
| `POST /api/loans/{id}/return` | 277 | 0 | 870 ms | 5.6 s |
| `GET /api/analytics/overview` | 80 | 0 | 13 ms | 27 ms |
| **All** | **1,628** | **0** | 100 ms | 2.9 s |

About 26 requests per second, **no errors**. Afterwards: 277 borrowed, 277 returned,
outbox empty, and Analytics counted 554 events: **every borrow and return was counted
exactly once**.

Why borrowing is the slow one: in this test all 50 users borrow the **same** item,
so each borrow waits for the one before it to lock that row and save (about 90 ms of
disk per save on this laptop). That is the price of never lending more than exists.
With many different items, borrows don't wait for each other.

## Not tested yet

- **One broker down out of three.** Needs the three-broker Kafka setup (Tesnim).
  With one broker, Kafka being down is covered by failure test 3.
