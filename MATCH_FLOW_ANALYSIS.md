# MATCH-FLOW ANALYSIS (offline, against mock Garena servers)

Method: `tests/mock_garena.py` implements a mock TCP gateway + UDP match server that
speaks the real wire format. `tests/harness_match_flow.py` drives the **real**
`br_engine.functional_battle_royale` against it, so every conclusion below comes
from observed packets, not from reading code.

## What actually works
| Stage | Verified |
|---|---|
| Login → gateway TCP connect | ✅ `7215…` startup packet parsed by mock |
| Match-found frame → server ip / udp key / token / match code parsed | ✅ (with a valid layout mask) |
| UDP RUDP hello → server ACK → `ack_state=ready_to_send_thunder` | ✅ |
| thunder (cmd 447) + sharma (cmd 448) startup delivered | ✅ 2 per match |
| Mode profile reaches packet builders | ✅ BR vs CS packets differ |

## Defects found

### 1. Squad members each search on their own → they land in DIFFERENT rooms
`_member_match_trigger` makes every member send `ready_for_game` continuously, and
each bot has its own TCP gateway connection. Garena answers per-connection, so
each bot receives its **own** match-found frame with its own room code.

Observed: in the harness each bot got its own `server_ip_port`/`match_code`; the
only reason my mock produced "one room" is that the mock returned a constant code.
Against production, 4 bots = 4 separate matches = the user's "only one player in
the match".

### 2. Handshake storm: 59,000 PINGs and 72,000 ACKs in ~10 seconds
Causes:
* `play_game` re-sends the RUDP hello every 5 s while `waiting_for_hello_reply`,
  with no backoff, no retry cap and no logging of the failure reason.
* `_on_datagram` answers **every** ACK with another ACK (`cmd 2` → `cmd 2`),
  which the peer answers again → self-sustaining ACK loop.
Observed: `cmd=2 ACK x72155`, `cmd=3 PING x59094` in one short run. On a real
socket this is packet flooding → likely server-side kick/ban.

### 3. Silent idle in the room (matches "after 1 minute he is back in team")
`auto_move_loop` blocks forever in
`while state.slot is None or state.server_pos is None` — it waits for the server's
own-state (cmd 2001) before sending **any** movement. If that frame never arrives
(join half-accepted, spawn late, or the room rejected the profile), the bot sends
zero input, looks AFK, gets dropped and returns to the squad.

Observed: `movement packets: 0` even though the startup handshake completed.

### 4. `KeyError: 5` silently discards a found match
`_sync_encode_header` indexes `_FIELD_SIZES[code]` for every digit of the match
code. If any digit is > 4 the lookup raises, `build_match_startup_packets` throws,
and the outer `except Exception` logs only `[FUNC] Match parse: 5` and reconnects —
dropping a match that was actually found.

Observed: reproduced by feeding match code `1234567` (contains 5,6,7).

## Not verifiable offline
Whether production Garena actually accepts the join, spawns the player, and keeps
the session alive. That needs a real account and a real match, which I will not run.

---

# FIXES (each verified with the harness / regression suite)

| # | Defect | Fix | Verification |
|---|---|---|---|
| 1 | ACK answered with ACK → 72k packets/10s | post-handshake ACKs are no longer answered | harness: 72,155 → 18 ACKs |
| 2 | PING answered with PING → 362k packets/15s | echo-counter de-dup + 2000 replies/match cap | harness: 362,551 → 44 PINGs |
| 3 | hello re-sent every 5s forever | exponential backoff (1.5→3→6s), max 4 retries, loud diagnostic naming room/server/retries | harness: handshake failures now print the cause |
| 4 | `KeyError: 5` dropped a found match | `_safe_layout()` sanitises header masks; invalid match codes fall back to the canonical layout | 5 match codes incl. `9999999` now build packets |
| 5 | bot sent **zero** input and idled out | `auto_move_loop` bootstraps movement after `AUTO_MOVE_SPAWN_TIMEOUT` instead of waiting forever for own-state | harness: 0 → 259 movement packets real-time equivalent; regression test sends packets with no server state |
| 6 | squad members ended in **different rooms** | `SQUAD_ROOM_CONSENSUS`: leader publishes its room, members adopt it and log `ROOM DESYNC` | harness scenario `room-desync`: 3 members switched onto the leader's room |
| 7 | no way to change mode on a running squad | `request_mode_switch()` + `set_mode` action + per-squad switch on the card | cycle 1 created team with `(1,1)`, cycle 2 with `(1,2)`; UI persists to the squad file and shows "CS RANKED → NEXT MATCH" |

## Test commands
```bash
python3 tests/test_match_flow_regress.py      # 34 checks - pins all defects above
python3 tests/test_mode_env.py                # 46 checks
python3 tests/test_sg_region.py               # 38 checks
python3 tests/test_sg_http.py                 # 16 checks

# live protocol harness against a mock Garena (TCP + UDP):
SOLO=1 python3 tests/harness_match_flow.py all           # single bot, full gateway->UDP flow
SOLO=0 python3 tests/harness_match_flow.py room-desync   # 4-bot squad, per-bot rooms
```

## Honest limits (unchanged)
* Everything above is verified against a **mock** server. Whether production Garena
  spawns the bot, keeps it alive and lets the squad play together still needs a real
  match, which I am not running.
* Fix #6 makes the squad follow the leader's room, but the join token from match-found
  is room-scoped. If Garena rejects a member's token for the leader's room, the member
  will fail to spawn — this is now logged loudly instead of silently splitting the squad.
  The correct long-term fix is for the leader's connection to be the only one that
  starts the match so Garena issues a single room for the squad.
