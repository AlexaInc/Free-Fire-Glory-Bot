# Reference CS Analysis — projectgtp/FFGuildGloryBot

University research documentation for the 7-phase investigation
(2026-12-11). Reference clone: `/home/user/FFGuildGloryBot-ref`
(depth-1 clone, single squashed commit `7f714f1`). README claims are
treated as untrusted; everything below comes from source inspection,
isolated test execution, or live evidence.

---

## 1. Reference architecture

"GOJO v8" — a split of a former single-file bundle (49,784 lines /
2.13 MB) into ~105 top-level modules. Entry: `main.py` (thin mode
dispatcher: menu / termux / web / cli / gen / homer / parallel /
`--check` preflight / `--tokens`). There is **no CS flag on the CLI**;
CS reaches the runner through the Hub (web/menu) as squad mode `CS`.

Two independent match stacks:

| Stack | Mode | Runner | Account file |
|---|---|---|---|
| BR | `rank_config.MATCH_MODE='BR'` (fixed; "changing this file does not add the other engine") | `br_worker.py` subprocess via `_run_stacked_br_pipeline` | `account_bd.json` |
| CS | game mode **15** | `homer_player/skilluse.py` subprocess via `_run_cs_pipeline` | `homer_player/accounts.json` (separate!) |

Isolation is enforced, not incidental: `execute_squad_pipeline` branches
`if mode == "CS": _run_cs_pipeline(...); return` **before** any BR step
(generate / like / join / br_worker). Step 15 (2026-12-09) removed an
earlier *silent BR fallback* that made CS squads play BR — the user had
proven it on his phone. Now a CS launch either runs the real CS bot or
is refused with the missing prerequisite named; a test
(`test_no_br_fallback_left_in_runner`) pins that. This is the exact
property our brief demands (CS must never invoke BR matchmaking).

CS pipeline contract (`cs_launch.py`):
- prerequisites: ≥4 accounts in `homer_player/accounts.json` + importable
  `protobuf_decoder`; refusal happens before any task/token is touched;
- command: `skilluse.py --region R --squads 1 --clan GID --matches 0
  [--pause-between-matches N]` with
  `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python`;
- success is counted only from the exact line `MATCH #N finished `
  (`is_cs_match_finished` deliberately rejects `failed`);
- honest limits: runner self-stops at `RUN_TIME_LIMIT = 8 h` and moves
  its accounts to `used_accounts.json`; the Hub monitors until its own
  24 h squad deadline.

Glory honesty is architectural: `squad_lifecycle.glory_delta()` only
reports a movement it actually observed ("no new glory credited" when
the total did not move); README states the old +100-per-match figures
were fabricated and removed (audit C7) — the API now reports glory as
null. Our brief's "never fabricate Glory" requirement matches this.

## 2. CS execution trace (launch → match completion)

1. **Mode selection** — Hub accepts mode `CS` → `execute_squad_pipeline`
   → `_run_cs_pipeline` (no BR fallback).
2. **Squad init** — inside `skilluse.py`: pops4 accounts, joins them to
   the clan itself, master creates the squad with
   `br_create_squad_pkt(field 3 = 15)` (the CS game mode; "mode 15 is
   already proven in skilluse.py"), slaves join by team code.
3. **Match config / auth** — auth datagram (`build_auth_packet`,
   env-only AES key/IV), hello `{aid}_2585` with an 8 × 0.8 s retry
   loop, keepalive from t0.
4. **Match-found** — `0300`-prefixed frame carries match id / server /
   udp_key / JWT; join is built from the found frame (gm/mm/map/mid),
   framed as 447 (`0x5E`, oid0) + 448 (`0x5A`, oid1) long-form
   JoinMatchReqInfo. (A *compact* 448 + mask `30412` + MatchMode 6
   constant path also exists in `homer_player/homer_worker.py`, but its
   own docstring marks it dead: **"M23: CS mode is not implemented in
   the live path"** — anugl_match_engine was deleted.)
5. **Movement** — starts before join with the reference map position
   `(128749, 15456, 590657)`, ungated; skill casting keeps its own
   guards.
6. **Match lifecycle** — state class tracks phase/round from cmd-1901
   GRI (`get_match_phase`: u16 blockLen + field runs; field 3 ≥ 0x10000
   = packed `start<<32|phase<<16|end`); phases PREPARE=1 / FIGHT=3 /
   ROUND_END=5 (`ff_match.py`); own-state echo (2001) = simulation live.
7. **Round transitions** — `cs_homer_lifecycle.CSHomerLife` watches the
   1901 round number: a *new numbered round* in PREPARE/FIGHT reopens a
   self-down player (only after a fresh self-position observation).
8. **Skill cast** — `homer_source.build_homer_content(5506, tick, x, y, z)`
   = `uleb(skill) + uleb(target=0) + zigzag × 4`, sent as 4 frames
   `(1412, 1414, 248, 250)`, msg_key `0x6B`, so=0, every reliable
   incoming frame acked `oid+1`. Cadence from `homer_config.py`:
   first cast +5 s, 8 attempts / 4 s window every 25 s, 0.5 s spacing,
   position age ≤ 5 s, cooldown 60 s (official Jan-2024 patch).
9. **Death/revive gate** — `CSHomerLife`: death cmds 107/139/256 whose
   leading entity varint is *our* full id set `self_down` (blocks
   casting); 393 or a new round clears it; `allows()` additionally
   requires our own slot and a fresh self-state. Their own status line
   reports `activation=unverified` — **the reference never proved its
   skill casts live either.**
10. **Match completion** — cmd **103** (server end) or cmd **4**
    (server disconnect, "UDP_BYEBYE") close the lifecycle; the runner
    prints `MATCH #N finished` / `failed`; the Hub records it and
    triggers a live glory refresh; requeue after 10–20 s (or safe-mode
    pause).
11. **Reconnect/error handling** — hello retry loop, per-frame
    try/except everywhere (malformed frames ignored, never fatal — a
    reliability sweep), connection resets counted and surfaced, squad
    liveness heartbeat (60 s) with a stale-squad sweep.

## 3. Key files

| File | Role | Verdict |
|---|---|---|
| `cs_launch.py` (151 L) | CS prerequisites + argv builder | solid, refusal-tested |
| `squad_runner.py` (2444 L) | Hub pipeline; `_run_cs_pipeline` | solid; BR/CS branch returns early |
| `homer_player/skilluse.py` (2359 L) | THE live CS bot ("FINAL v3") | live-proven by author; no automated tests |
| `cs_homer_lifecycle.py` (153 L) | death/close/round observation gate | sound logic, activation unverified |
| `homer_config.py` / `homer_source.py` | cadence + content schema | byte-identical to our port |
| `homer_equip.py` / `homer_auto_equip.py` | GiveAccountNewbieRoles + SelectPresetLoadout | same fields as our equip |
| `squad_lifecycle.py` (320 L) | BR squad lifecycle + glory_delta | honest-by-design |
| `homer_player/homer_worker.py` (190 L) | compact-448 CS path | **dead code (M23)** — not integrated |
| `rank_config.py` | BR-only queue | proves stacks are separate |
| `tests/` (60 files) | launch/lifecycle/glory-honesty tests | no wire-level CS tests at all |

## 4. Differences vs Free-Fire-Glory-Bot

- **Model**: ref = Hub spawning a *separate* CS process with its own
  account file; ours = one engine where CS is a per-squad mode
  (`mode=CS_RANKED`, `_cs_flag`) sharing login/pool infrastructure with
  BR but with disjoint matchmaking paths.
- **Already equivalent (verified byte-level or behaviorally)**: content
  builder, preset fields (50462976 / 414929892933512066), burst
  cadence, hello-retry, ack-every-reliable-frame, found-frame-driven
  join (447/448), map position, cmd103 end, own-state → active.
- **Gaps the reference had and we did not**: server-disconnect close
  (cmd 4), self-down death gate, decode of 139/256/393.
- **Gaps we had and the reference did not**: live proof of join /
  own-state / ACTIVE (runs #13/#14/#19), the cmd-250 foreign-ack fix,
  wire-layout regression tests (their suite never touches the wire).

## 5. Integrated changes (this brief, Phase 3)

All in our repo; BR untouched except decode-set additions that fall
through the BR dispatch unchanged.

1. `cs_state.py` — `CMD_BYEBYE(4) / CMD_PLAYER_JOIN(101) /
   CMD_PLAYER_DEAD(107) / CMD_KNOCK_DOWN(139) / CMD_PENDING_REVIVE(256)
   / CMD_NOTIFY_REVIVE(393)` + strict varint readers ported from
   `cs_entity.read_uint` / `join_identity`.
2. cmd **4 → MATCH_END** (`server_disconnect4` event, movement and
   skill gates apply) — reference closes on 4 or 103.
3. cmd **101 → self full-entity capture** (uid == our account id), so
   death frames can be attributed; unparsable → fail-open.
4. **Self-down tracking always on** (diagnostic events `self_down` /
   `self_revive`), **enforcement opt-in** via `HAZU_CS_DEATH_GATE=1`
   (default OFF because the reference itself marks activation
   unverified and our first live cast proof is still pending).
   Revive paths: cmd 393 self, or a new numbered round in
   PREPARE/FIGHT — both then require one fresh own-state before
   casting again (reference semantics).
5. `br_engine.py` — added `UDP_BYEBYE`, `RUDP_KNOCK_DOWN`,
   `RUDP_PLAYER_Notify_Enter_PENDING_REVIVE`, `RUDP_NOTIFYREVIVE` to
   `_CS_MSG_NAMES` so those frames decode. `_sync_classify` returns the
   raw name for all four, so the BR dispatch falls through exactly as
   before (decode ≠ behavior change); CS-side `cs_sm` feeding was
   already gated on `cs_sm is not None`.
6. `tests/test_cs_state.py` — three new scenarios
   (`server byebye`, `self-down gate on`, `gate off default`) +
   decode-set assertion extended to 4/101/107/139/256/393.

Evidence: `cs_state` suite **129/129** (was 99); full repo suite
**344/344** (was 314) after integration; `br_layout_fallback_pinned`
still green; pool 336/336 ACTIVE; squad y1 re-forms and searches
(v22 restart,20:13:31).

## 6. Bugs / root causes found in the reference (Phase 1–2)

1. **Fresh checkout cannot run its own test suite**: `probe_clan_glory.py:30`
   does `open(ROOT / ".env")` unguarded at import while `.env` is
   gitignored → 5 test files fail at collection (we worked around with a
   dummy `.env` of placeholder hex).
2. **`flask` missing from `requirements.txt`** though `web_flask.py`
   imports it → 15+ collection errors until installed manually.
3. **`quarantine/protect.py.QUARANTINED.txt` is not in git** but
   `test_protect_not_present_as_code` asserts it exists → guaranteed
   failure on a clean clone.
4. **A committed-real-log dependency**: `test_real_dec8_log_parses`
   needs `live-run-2026-12-08.log` (never committed).
5. **README's "55 passed" is stale** — the suite is 680 tests.
6. **Dead CS path** (`homer_worker.py`, M23) kept next to the live one —
   easy to integrate by mistake; we did not.
7. Historical (fixed in their tree, useful context): the silent BR
   fallback for CS mode (Step 15), fabricated glory numbers (audit C7),
   secrets hard-coded (moved to `gojo_secrets.py` env vars).

Isolated run results (venv, dummy env, `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python`):
- `python main.py --check` → **READY, exit 0**;
- `pytest tests/ -q` → **676 passed, 3 failed, 1 skipped** — all three
  failures are the fresh-checkout defects above (data/quarantine/UI
  markup), none are CS code defects;
- CS-targeted subset (`test_cs_launch`, `test_squad_lifecycle`,
  `test_glory_no_match`, `test_glory_refresh`, `test_imports`,
  `test_engine_imports`) → **49/49 passed**;
- all CS modules import cleanly with dummy env; `skilluse.py` parses
  (2359 lines) and its `main()` runs only under `__main__`.

**Not proven by any of this**: the reference's live match behavior. Their
suite never executes a wire frame; their own status line says
`activation=unverified`. Mock/launch tests prove the *plumbing and
refusals*, nothing about a Garena match.

## 7. Phase 5 — Guild Glory (guild 3108221611), read-only

Method: our own `GET /api/clan/info?clan_id=3108221611&refresh=1` →
`fetch_clan_info_live` → POST `/GetClanMainPageInfo` + `/GetClanMembers`
(the same read-only endpoints the reference probe uses; no state change
on the server; no bot squads moved into the guild).

| Reading | Time | total_glory | weekly_glory | Source |
|---|---|---|---|---|
| before | 2026-12-11 20:15 | **0** | **0** | server, `sync_ok: true` |

Server-reported guild facts: name **BTTST**, region SG, level 1,
capacity 20, members 1, captain 8382898930, honor_points 202650
(honor ≠ glory). The local `glory.json` counter (5313) is a *local
estimate* (+1 per detected match finish) and is explicitly **not** a
server-reported glory value. No Glory will be claimed for this guild
unless the server itself reports a change.

## 8. Remaining limitations

- Live `[CS-SKILL] seq=` cast verification on the current squad is
  still pending its first match-found (queue has been dry); the cmd-250
  fix is live in the running build.
- The integrated death gate is unit-tested but needs a live death/revive
  observation before it may be enabled (`HAZU_CS_DEATH_GATE=1`).
- Round-change revive assumes PREPARE/FIGHT phases (reference condition),
  marked as an assumption in code.
- cmd-4 close is state-only; socket teardown still relies on 103/EOF
  (matches current reference usage, no reconnection implemented).
- Reference BR/CS equivalence for *sustained* play (8 h runs) is
  unverified here — single-session evidence only.
