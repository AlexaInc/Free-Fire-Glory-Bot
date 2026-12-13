# Phase 4–5 Live Progress — 2026-12-13 (squad hz1, BD)

Squad: `teams/group_hz1.json` — 4 accounts (8563154148/4413/4728/5093), clan hz1, region BD.
Cohort: the 8-account BD rebuild (post user-ordered wipe). Suite: **24/24 files PASS**.

## Phase 4 — Match joining: **PASS (live)**

Evidence (process `hazu-bot-squad-hz1-spawnfix-3f432109` and earlier runs today):

1. **Squad forms 4/4 and starts only when full** (requirement 7):
   `[15:05:11] [SQUAD] Forming team (4/4 online)` → invites →
   `[15:05:12] [SQUAD] Full team (4/4) ready!` →
   `[15:05:12] [SEARCH] Searching BR Ranked match (BD, 4/4 squad, 180s timeout)...`
2. **Match found in <1 s, all 4 workers on the same server** (requirement 9):
   `[15:05:12] [MATCH FOUND] … -> connecting UDP...` ×4 →
   `[MATCH FOUND] … -> 43.173.170.107:10015 | Match #1 (1 live) · Instant reconnect` ×4
   (later cycles: 43.173.171.99:10016, 43.128.121.149:10017 — same endpoint for all four).
   Members log `joins leader room … (same as leader)` — one shared match instance.
3. **No re-queue during a live match** (old "6 matches/30 s" bug stays fixed):
   `[15:05:13] [SQUAD] 19420330824 holding — squad match in progress (live=1, limit=1)`.
4. **Failed-matchmaking recovery ladder (requirement 10) proven during the CS dead-queue period:**
   - `14:44:20 [SEARCH] Still searching 184s / 180s` → `No match in 180s -> restarting search (cycle #1)` → squad re-formed 4/4 in ~1 s.
   - `14:47:27 [SEARCH] 2x search timeouts -> refreshing login session for squad` →
     `[RECONNECT] Cache expired` → guarded re-login (NLE 200) → re-form → search again.
   - start_match_team resend cadence bounded at ~12 s while searching (not a packet storm).
5. **Mode switch is squad-wide** after fix `8d36b1d` (see below): all four workers print
   `[MODE] … -> BR Ranked (mode=1 match_mode=1 cs=0)`.

Note on mode: CS_NORMAL queue is dead in BD (4 search cycles × 180 s, zero `0300` frames).
Squad switched to BR_RANKED via the supported `set_mode` API (persisted to the team file).
BR fills instantly.

## Fixes committed today (local `main`, no push)

| SHA | What |
|---|---|
| `8d36b1d` | **Mode switch reached only the first worker.** `request_mode_switch()` queues `ts['mode_pending']`; the first worker to start a cycle consumed it and updated only its own binding + launch profile. The leader's restarted session kept queueing CS_NORMAL (mode=15) against a dead queue while the team file said BR_RANKED (live evidence: member 19420333659 applied the switch at 14:53:57, leader reconnected the same second and printed/searched CS). Fix: `apply_squad_mode_resync()` re-reads `ts['mode_active']` in every mode-consuming scope (coordinator entry + start_match loop, member trigger, match-found read loop). New `tests/test_mode_switch_resync.py` (12 checks). |
| `7c1fbff` | **BR bootstrap position was (0,0,0)** — the in-code comment itself says "(0,0,0) is outside the playable area and the server drops such sessions"; only the CS path used the reference map coordinate. Fix: bootstrap with the skilluse.py reference position (128749, 15456, 590657) for both modes (REF brief §2.5). +2 checks in `test_match_flow_regress` (36/36). |

## Phase 5 — In-match control: **BLOCKED at player spawn (open)**

**Blocker (exact):** after a successful match join, the server never sends the own-state
frame (S2C `cmd2001`), never sends `cmd101 PLAYER_JOIN`, and never spawns the player.
`loading_end (cmd899)` retries every 8 s indefinitely.

**Evidence (every run today, and every historical run):**

```
[CS-DIAG] #1 cmds[3x70, 2x19, 1x1, 100x1] | undecoded 0 | 2001 seq 0 | slot 0 |
          udp_frames_in=91 | srv_ack=3 acks_in=19
[LOADING_END] #1 cmd899 x2 retry (still no own-state)   (repeats for minutes)
```

- Inbound cmds seen: `1` (UDP_HELLO), `2` (UDP_ACK), `3` (UDP_PING), `100` (RUDP_JOIN_MATCH ×1).
  `undecoded 0` — every frame decrypts correctly (key/iv valid).
- Outbound chain completes: cmd0x65 auth → hello (reply received, ack_state advances) →
  thunder+sharma (cmd447/448 join, "Startup delivered") → loading_end pair (startup +
  join_match triggers) → cmd2000 clock ticks. Server ACK counter stays at `srv_ack=3`.
- `MATCH FOUND` ×8 per run = 4 workers × 2 lines (endpoint line) — one match, not a loop.
- **Historical:** every prior run in this workspace (NA squad Dec 12–13, parity, gs-handshake,
 899 experiments) shows `2001 seq 0` across thousands of diag samples. In-match spawn has
  **never** worked here; Phase 5 is greenfield live work, not a regression from today.

**Ruled out today:**
- GS gateway envelopes (`HAZU_GS_HANDSHAKE=1`: `join-ready(20)` + `start-game-ready(18)`
  sent, no observable server effect — matches the documented earlier A/B; stays default OFF).
- Bootstrap position (0,0,0) → fixed (`7c1fbff`), necessary but not sufficient: still
  `2001 seq 0` afterwards.
- Timebase/timeout bug in the search ladder — investigated, timebases are consistent
  (monotonic everywhere); the ladder fired correctly (see Phase-4 §4).

**Remaining hypotheses (in order, none yet tried):**
1. JOIN_MATCH reply semantics — we answer `ack(104, b'\x02\x00')` once; needs byte-level
   comparison against the reference skilluse JOIN handling (repo has no live capture of
   the server's post-join expectation).
2. A missing client→server frame between 447/448 and spawn (protocol enum list has
   `RUDP_JOIN_MATCH_PREPARE/POST/FINISHED`; 447/448 are prepare/post — the FINISHED
   leg may be a separate C2S frame we never send).
3. Account/queue gate: level-2 accounts in BR Ranked — placement/level gate could hold
   spawn (no unranked BR mode exists in `MATCH_MODES` to A/B this without adding a mode).
4. Server-side session timeout — the wedged match may eventually drop us (cmd4/103);
   observing whether the squad auto-recovers to a fresh cycle.

**Constraints honored:** no invented packet values, no spoofing/anti-cheat bypass, no
silent 3-player reduction, NLE guard untouched (all relogins today: NLE 200 ×4),
mocks not counted as live evidence, no push without approval.

## Live process

`hazu-bot-squad-hz1-spawnfix-3f432109` (pid 89223, `HAZU_FRAME_LOG=1 HAZU_CS_DIAG=1`),
BR_RANKED, stuck in match #1 since 15:22 (spawn-blocked, holding gate active).
Monitor `nle-tier-monitor-4460fb5b` unchanged. jwt window ≈ until 22:29 UTC Dec 13.
