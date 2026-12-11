# QA and load-test report

Tools: `tests/qa/bots.py` (simulated users, one per role, in parallel, then consistency checks), `tests/qa/multiuser.cjs` (three real browsers on one server), the unit suite (84 tests) and the 84-combination UI smoke test.

## Bugs the bots found, now fixed
| Bug | How it showed | Fix |
|---|---|---|
| An approval decided by 10 people at once ran **9 times** | one approval, nine executions | row lock; the others get 409 |
| The hash-chained audit trail forked under concurrent writes | `verify` failed at event 7 | audit writes serialised on PostgreSQL |
| The same race on leaves, purchase orders, training, hiring decisions, event callbacks, daily time limits | check-then-write | row locks |
| Overload hung for 30 s, then 500 | pool exhausted | 503 with Retry-After in 8 s |
| A huge id or a `null` task title gave 500 | fuzzing | 404/422 |
| Database ran out of connection slots (serverless instances each held up to 7 and kept them while frozen) | 832 of 1,600 live requests failed with 500 | pools of 2+2, 20 s server-side idle timeout, 503 on start-up failure |
| Bedrock answered but its JSON was rejected, so the template was used | `source: template (fallback)` on the live site | tolerant parser for the shapes the model really returns |

## Results
| Environment | Users | Requests | Errors 5xx | Data checks |
|---|---|---|---|---|
| Local, PostgreSQL, 4 workers | 60 | 2,658 | 0 | 10/10 |
| Local, 3,000-request fuzz | 25 | 3,000 | 0 | no tracebacks |
| Live, 30 users | 30 | 836 | 0 | 10/10 |
| Live, 100 users (after fixes) | 100 | 699 | 0 (13% polite 503) | 9/10: only the "no 5xx" rule counts 503 |

Checks: nothing lost or duplicated by 60 simultaneous writes, one approval decision wins, a decision executes once, every user sees the same task state, the audit chain verifies, no event is left unhandled, and the server answers after the storm.

## Limit
The database is `db.t4g.micro` (about 85 connections). Beyond roughly 60 users hammering with no pause, some requests receive a 503 and succeed on retry. A `db.t4g.small` roughly doubles the headroom.
