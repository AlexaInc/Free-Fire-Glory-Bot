# Bug A — Emulator players "take extremely long / often never find a match"

**Status: ROOT-CAUSED & FIXED (2026-12-11).** Verified by A/B tests, a16-player
pool test, and sustained-hold runs (`/home/user/hazu_run.log`, `hazu_hold2.log`).

## Symptom

Emulator accounts searching with a team (`BR_RANKED`), same region `BD`, same
`start_match_team` code path as mobile: `No match in 45s` forever, matches = 0.
The identical squad with mobile accounts pops in ~1–5 seconds (A/B control:
mobile `45277447327` matched on its first search, ~30 matches / 7 min).

## Root cause (layered)

### 1. Garena's emulator-only ranked pool (the environment)

Since the Garena platform split (announced 2021–2023, "Emulator Matchmaking
Pool"), emulator-flagged accounts **queue against emulator players only** for
BR and CS *ranked*. The pool is sparse, and per community reports it lacks the
mobile pool's bot-fill — real emulator players are needed to fill lobbies.
Mobile queues (and the bot-filled casual path) pop almost instantly; emulator
queues wait minutes. (References: Garena support announcement, Sportskeeda,
Free Fire Mania — see session notes.)

This is the *environmental* root cause. It cannot be "fixed" in the client —
and must not be bypassed (no platform spoofing: `client_type=2` is what keeps
us in the legitimate emulator pool alongside real emulator players).

### 2. Our watchdog cancelled the queue before the pool could pop (the bug)

Effective queue hold was `min(MATCH_SEARCH_TIMEOUT, MAX_SEARCH_ATTEMPTS × 10s)`
= min(45s, 12 × 10s) = **45s**, and the pool's pop tick is **~60–125s+**.
Every attempt was cancelled before the server could serve it — so even when the
pool *was* ready to pop, we had already re-queued (and reset our timer),
chasing our own tail. The log message prints the *timeout constant* regardless
of which cap actually tripped ("No match in 600s" fired at 125s when
attempts=12 was the binding cap).

**Decisive evidence** (`hazu_hold2.log`, sustained 16-player run, attempts=60):

```
12:36:50–12:37:52  4 squads (16 emu accounts) enter queue (staggered)
12:38:53–54        12/16 accounts MATCH FOUND -> 43.173.171.26:10017
                   (fA + fC + fD — the first squad queued ~123s earlier)
```

All previous runs holding the queue ≤ ~125s (45s, 93s, 120s caps) got **0**
matches; the first run that held past the tick matched **12 players into one
lobby**. `start_match_team` + the `0300`/len≥150 match-found detection are
therefore correct — they were never the problem (the same code pops mobile
matches in seconds).

**Fix:** `MATCH_SEARCH_TIMEOUT` 45 → **180s**, `MAX_SEARCH_ATTEMPTS` 12 →
**24** (br_engine.py constants) — set *above the measured pool tick* (evidence,
not a blind increase), below the x2 session-refresh (360s). Mobile is
unaffected (pops in seconds).

### 3. Secondary defects found & fixed en route

| Defect | Fix |
|---|---|
| Leader death: `except Exception` in `run_account_worker`'s `finally` missed `CancelledError` from `await t` (leaked from `informational`'s `reader.read` when the leader was cancelled) → squad leader exited every ~2 min, squad never re-formed | `finally` now catches `CancelledError`, re-raises only if `current_task().cancelling()`; `account_loop_guest` respawns leaked children instead of dying (br_engine.py) |
| Broken registration: accounts created with **no region binding** (`lock_region=""`, `lock_region_time=0`) get the gateway reject frame `0b00000004100b200b` on *every* connect, forever — a ~17s reconnect loop that can never succeed | `_wrong_region()` in guest_generator now treats "no binding at all" as broken → choose_region + re-login + discard/retry; `account_loop_guest` stops a worker after 5 session-ends/120s and marks it `ERROR` instead of spinning |
| `cache_invalidate()` could not fix that loop: `cache_get`'s accounts.json fallback rebuilds the same entry, so the loop re-uses it endlessly | covered by the two fixes above (registration validation prevents such accounts; the fast-end guard stops any that slip through) |
| `process_account_uid_pass` / `process_account_token` used `mresp.account_id` unguarded (empty field-1 → `str(None)` = guest-uid session) | JWT-claims fallback (`_jwt_account_id`) + hard failure with a clear error |
| Launch profiles keyed by auth-uid, read by game-id → every account ran `env=mobile` defaults despite `emulator` being set | `run_account_worker` reads `_ACCOUNT_LAUNCH_PROFILE[auth_uid]` first (verified live: `[MODE] ... env=emulator`) |

## Verification

- Offline: **191/191** tests green (`test_match_flow_regress 34`,
  `test_mode_env 46`, `test_sg_region 38`, `test_sg_http 16`,
  `test_device_env 57`).
- Live A/B (`hazu_run.log`): mobile 4/4 matched in seconds; emulator 0/0 under
  the old caps (reproduced the bug).
- Live sustained (`hazu_hold2.log`): 16 emu queued, **12 matched into one
  lobby at ~123s**, 0 worker deaths, 0 leak events across refresh cycles.
- Live final (`hazu_final.log`): `env=emulator` in every `[MODE]` line, 180s
  holds holding, all 16 accounts `SEARCHING`, no deaths / kick loops / errors.

## Operational guidance

1. **Stack squads per region.** The emulator pool pops lobbies from the queued
   emulator population; running 4 squads (16 players) in one region (as the
   user's config does) is what made the lobby form. A single squad may wait
   several minutes for real emulator players — that is the pool, not the bot.
2. **Expect minutes, not seconds, between emulator matches** — even healthy.
   Mobile remains instant.
3. Accounts that still hit the `0b` reject loop are marked `ERROR` by the
   fast-end guard; re-create them (registration validation should prevent
   recurrence).
4. Do not "fix" slow matches by lowering the pool expectations again: the
   180s/24-attempt hold is the measured requirement of the emulator pool tick.
