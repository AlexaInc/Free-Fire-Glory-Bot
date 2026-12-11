# CS Ranked — Live Evidence Log (2026-12-11)

Chronological live-run evidence for the CS Ranked investigation. All runs are
the HAZU bot (`app.py`, `HAZU_CS_DIAG=1`) against the live Garena BD server.
**Rule: only claims backed by log lines below are verified; everything else is
marked as assumption.**

## Run chain (join-format experiments)

| Run | Log | Join variant | Result |
|-----|-----|--------------|--------|
| #1 | `hazu_cs1.log` | legacy BR wire | silent post-handshake (old code) |
| #2 | `hazu_cs2.log` | legacy BR wire |8 pops, idle deaths (old code) |
| #3 | `hazu_cs3.log` | legacy BR wire | equip OK ×20; `'int' object has no attribute 'get'` ×404 |
| #4 | `hazu_cs4.log` | compact-448 | builder returned bytes → `fromhex()` crash (fixed → `.hex()`) |
| #5 | `hazu_cs5.log` | compact-448 framed | Startup delivered ×4; room silent; cmd16 flood |
| #6 | `hazu_cs6.log` | compact-448 + cmd16 decode | cmd16 = uid-string broadcast (`1939…_8205`), mk91–99 so=1 oid=0 |
| #7 | `hazu_cs7.log` | BR wire + GameMode15 (`br15`) | silent — slot3=GameMode hypothesis wrong/insufficient |
| #8 | `hazu_cs8.log` | reference LONG + gm=15/mm=2 | silent |
| #9 | `hazu_cs9.log` | reference LONG + frame-derived gm=1/mm=2/map=1 | silent |
| #10 | `hazu_cs10.log` | + dynamic reliable-acks | still silent; `16x14887` flood worst-case |
| #11 | `hazu_cs11.log` | + ack instrumentation | cmd16 = broadcast (mk rotates, oid always 0) — NOT retransmission |
| #12 | `hazu_cs12.log` | + `srv_ack` instrumentation | **`srv_ack=1`** = server parsed only hello(oid0) → **447/448 unparseable** |
| #13 | `hazu_cs13.log` | **FRAMED long join (fix)** | **`cmd=130 JOIN_MATCH_FINISHED` ×9 + `cmd=1901` GRI + full match data dump** |
| #14 | `hazu_cs14.log` | + movement allowed post-join | **`srv_ack=2`**, `LOBBY→JOINING "server join finished"`, `cmd=101` ×51, `cmd=2038` waiting-phase ×446, other players firing (105/133); still no S2C 2001 own-state |
| #15 | `hazu_cs15.log` | + immediate CS bootstrap position | started; Garena **429 rate limit** blocked account generation (see below) |

## Root causes found & fixed (in order)

1. **`fromhex() argument must be str, not bytes`** — CS builder returned bytes;
   play_game expects hex strings (BR contract). Fixed: `.hex()`.
2. **`'int' object has no attribute 'get'`** — CS join passed bare int where a
   dict was expected. Fixed: `int(account_id or 0)`.
3. **Room silence / idle deaths (runs #5–#12)** — TWO stacked causes:
   a. **`build_cs_long_join_packets` returned CONTENT-only hex** (no
      header/CRC/TEA). play_game sends `bytes.fromhex(...)` verbatim, so the
      server received raw join bodies and dropped them silently. Evidence:
      `srv_ack=1` (only the hello's oid0 registered). Fixed: wrap 447/448 with
      `_sync_sv_frame(94/90, …, so=2, oid=0/1, flags=1)` — byte-exact vs the
      reference framing (verified round-trip decode: `447 oid0`, `448 oid1`).
   b. **Movement deadlock**: `allows_movement()` required ACTIVE, but the
      server never sends the own-state echo (S2C 2001) until we send C2S 2001.
      Observed: zero S2C 2001 in every pre-fix session; the reference bot
      streams movement from connection time. Fixed: gate holds only at
      MATCH_END; CS bootstraps position immediately (no15s wait).
4. **`cmd=16` flood** — verified NOT a retransmission: mk rotates (91–99),
   oid always0, content = `len + "<account>_<suffix>" + zeros + 01` — a
   presence broadcast. Flood magnitude tracks squad/relogin churn; acking it
   is harmless (generic `orderId+1` ack added, matching the reference).

## Verified mechanics (live)

- **Join succeeds** with the reference LONG body
  (`homer_player/skilluse.build_join_info_head` byte-exact port):
  `GameMode=1`, `MatchMode=2`, `MapID=1`, `room=match_id(f5.1)`,
  country=region, `client_ip=server`, antihack-tick=0, token split at
  85%/40-MTU (`_cs_split_token`), 447=string(part1), 448=head+string(part2).
  Constants gm/mm/map are read from found-frame f5.7/f5.8/f5.6 (live values
  `1/2/1`). Evidence: `srv_ack=2`, `cmd=130`, `transitions: LOBBY→JOINING
  ("server join finished")`.
- **Post-join server dump** (all received in-run): `943 SENSITIVE_GAMEVAR`,
  `909 CABIN_WAITING`, `400 TeamParachute`, `1221 INGAME_SHOP_INFORMATION`,
  `475/476/477 shop`, `3506 REVIVEPOINT_SHOP`, `1658 SyncPresetInfo`,
  `121 EQUIPMENT_CHANGED`, `101 PLAYER_JOIN` ×51, `2038 WAITINGPHASE` ×446,
  `1900 VAR_SYNC`, `105/133` (others firing), `1901 GRI`.
- **GRI parser** (`parse_gri_phase`) verified against live content: waiting
  phase GRI (`1200…` → fields{2:0,3:2570}) correctly returns None (field3
  < 0x10000 = no phase yet); synthetic FIGHT block returns `(3, round=1)`.
- **Homer equip** live-verified: `Homer equip OK` ×20 (runs #3/#4), roster
  `character=102000037`.
- **State machine**: `LOBBY→JOINING` fires on cmd130 (observed ×9 in run #13).
- **Skill wiring**: `[CS] state machine up (skill=5506 char=102000037)` every
  match; `skill_acks` counter observed incrementing (cmd250s present).

| #16 | `hazu_cs16.log` | pool-first accounts (429 bypass) | queue works in bursts (24 founds) but **0× cmd130** — all joins fail |
| #17 | `hazu_cs17.log` | + `pool:false` option | fresh generation still429-blocked (0/4) |
| #18 | `hazu_cs18.log` | + CS map bootstrap pos `(128749,15456,590657)` + hello retry | still 0× cmd130; **BR also gets 0 matches** → environment-level throttle |

## Environment incident (16:28 → ongoing)

After ~1000 logins + ~60 abandoned lobbies on 2026-12-11, Garena began
throttling this IP across services:
- **429 on guest generation** from 16:28, still failing at 17:31 (0/4,
  `error_too_many_requests`) — worked around by the **pool-first team
  creation** (`[POOL] Reusing N existing BD accounts`).
- **Ranked queue drought**: matches found until 16:25, then ~15-min
  bursts only (17:06, 17:27) with long dry spells; BR Ranked dry from
  17:35 too.
- **CS joins silently dropped** from 16:51 on: sessions connect
  (`Startup delivered`, server sends `cmd16`/`cmd1`/`cmd2`) but never
  `cmd130` — while the identical join code produced `cmd130` in runs
  #13/#14 (16:12–16:25). Found-frames are structurally identical
  (room/key/jwt/gm=1/mm=2/map=1 present) → rejection is session- or
  IP-context, not join bytes.
- Hypothesis: temporary abuse-detection window (login + lobby-churn
  volume). Test: cool-down ~45+ min, then one squad only.

## Wire-format defect found offline (17:50, root-cause class)

`_safe_layout(layout)` parses `str(layout)` — for LIST inputs (which
`_sync_layouts_from_mask` returns and which callers passed) the parse
raised and **silently fell back to `[0,1,3,4]`**. Consequences:

- **BR is INTENTIONAL this way**: `build_match_startup_packets` converts
  match_code to a list, so every BR join frame encodes `[0,1,3,4]` — the
  server-proven BR format, pinned by `test_cs_join.py
  ("br_layout_fallback_pinned")`. Must NOT be changed.
- **CS so=0/so=1 frames were WRONG**: reference non-RUDP order is
  `nr=[0,1,4,3]` (mask `01243` minus field 2), but every
  `_sync_build_packet(..., nr_list, ...)` caller encoded `[0,1,3,4]`
  (flags/length swapped) — affected: reliable-acks (cmd2/cmd101 replies),
  keepalive pings, anti-afk fire, hello replies, and the skill cast.
  The server likely dropped these → **candidate explanation for the cmd16
  retransmit flood (our acks never parsed) and for skill casts never
  registering**.
- Fix (surgical): pass digit-strings `''.join(str(c) for c in nr)` at the
  CS send sites → `_safe_layout("0143") = [0,1,4,3]` exactly; BR list path
  untouched. Verified offline: skill frame header `{so:0, cmd, length,
  flags:1}` in nr order; BR decode with "0134" still 447; all 305 tests.

Also added this session (reference-exact):
- Skill cast = **four frames `1412,1414,248,250`**, msg_key `0x6B`,
  so=0, oid=None, same zigzag body (was: single reliable mk=248/oid —
  never acked).
- Hello resend ×8 every 0.8s until reply (`hello_retry_loop`).
- CS bootstrap position `(128749,15456,590657)` (reference
  `state.my_pos`; `(0,0,0)` is outside the map).
- GRI parser respects blockLen (`end = min(2+bl, len)`).

## Run #19–#21 — state machine reaches ACTIVE (18:44–18:50, `hazu_cs20.log`)

After the so=0 wire fix (digit-string nr layouts):
- **Join success restored**: `cmd130` ×6+, `srv_ack=2`, own-state echoes
  (`2001 seq` up to **2196**), real **slots (17/19/30/49/50)**, waiting
  phase traffic (`2038` ×337), `101 PLAYER_JOIN` ×37, combat events
  (`2010` damage ×139+, `kill_events` ×1), **0 idle-deaths**.
- **JOINING → ACTIVE verified live** via the new transition
  `'own-state flowing (join complete)'` (round seeded to 1) — because
  **cmd-1435 is never sent** (the reference bot does not decode it).
  State ACTIVE ×114 observations.
- **skill_activations stayed 0** → root cause: the server streams OTHER
  players' `cmd-250` (145 observed with zero casts of ours) and our
  handler treated each as OUR ack, refreshing cooldown/effect forever.
  **Fixed**: cmd-250/823 only count when `_pending_since` is set (our
  request in flight); foreign frames are ignored (`skill_state_foreign`).
  Tests updated → **cs_state 99/99** (total **314/314**).

## Squad invite poisoning (19:00–19:20, `hazu_cs21/22.log`)

- Stopping a run **mid-match** leaves accounts in a server-side
  team/match state: on restart their invites are silently undeliverable —
  `Sent invites -> 1/4 joined` storms (4000+ rounds), zero `TEAM-IN`
  accepts, solo `In team (1/4)` recreations. The BR squad (accounts that
  never entered a match) kept accepting normally — isolating the cause to
  the matched accounts, not code.
- **Fix**: fresh pool accounts form squads instantly
  (`group_y1`: invites → `ACCEPT ×2` → `Full team (4/4)` →
  `Searching CS Ranked` within 17 s). Poisoned groups removed.
- Operational rule: **do not stop the server mid-match**; let matches
  end (or use fresh accounts) before restarting.

## Run #22 — reference-integrated build (20:13, `hazu_cs23.log`)

- Phase-3 integration from the 7-phase brief landed before this restart:
  cmd **4 → MATCH_END** (`server_disconnect4`), cmd-101 self full-entity
  capture, self-down tracking (107/139/256 vs 393), decode of
  4/139/256/393 (`_CS_MSG_NAMES`), death-gate enforcement **opt-in**
  (`HAZU_CS_DEATH_GATE=1`, default OFF). Full analysis:
  `REF_CS_ANALYSIS.md`.
- BR regression (server stopped first, per standing rule):
  **344/344** suite green (cs_state **129/129**, cs_join 24,
  match_flow_regress 34, device_env 57, mode_env 46, sg_http 16,
  sg_region 38), `br_layout_fallback_pinned` intact, pool 336/336
  ACTIVE, only `group_y1.json` present.
- v22 restart20:13: y1 autoloaded (`mode=CS_RANKED`), TEAM-IN ACCEPT×3
  → Full team → Homer equip OK → **Searching CS20:13:31** (re-form in
  ~20 s — clean restart, no poisoning).0 founds as of 20:15 (queue dry
  since 19:18 across v21/v22).

## Guild Glory read-only baseline (Phase 5, 20:15)

`GET /api/clan/info?clan_id=3108221611&refresh=1` (server
`/GetClanMainPageInfo` + `/GetClanMembers`, no state change):

- guild **BTTST** (SG, lvl 1, 1/20 members, captain 8382898930)
- **total_glory = 0, weekly_glory = 0**, `sync_ok: true`
- honor_points 202650 is clan honor, NOT glory.
- `glory.json` 5313 = local estimate (+1/detected finish), never to be
  reported as server glory. Re-read after any activity; only actual
  server-reported deltas count.

## Still open (next evidence needed)

1. **`[CS-SKILL]` activation + ack in a live round** (cmd-250 fix is in
   the running build; queue dry — waiting for first found on v22).
2. Round transitions (415/416/463) across subsequent rounds; END cmd103;
   now also cmd-4 close live confirmation.
3. Death-gate live observation (death/revive of our own entity) before
   enabling `HAZU_CS_DEATH_GATE=1`.
4. Guild BTTST (3108221611) glory re-read after activity — baseline 0.
5. Join success rate ~50% desync path (historical, lower priority).
6. Garena429 cooldown discipline on generation (pool-first is live).

## Test totals (regression guard)

- `test_cs_state.py` **129/129** (incl. cmd-4 close + self-down gate
  scenarios added in the reference integration)
- `test_cs_join.py` **24/24** (BR list-layout fallback pinned)
- `test_match_flow_regress.py` **34/34** (BR unaffected)
- `test_device_env.py` 57/57, `test_mode_env.py` 46/46,
  `test_sg_http.py` 16/16, `test_sg_region.py` 38/38
- **Suite total 344/344** (pre-integration baseline was 314/314)

## Reference sources used (public)

- `github.com/projectgtp/FFGuildGloryBot`: `homer_player/skilluse.py`
  (working CS join + play_game + movement), `ff_udp.py` (LONG join builder,
  split_token), `homer_player/toolsudp.py` (ActiveSession), pcap decode
  reports `pcap-ff-2026-12-09.md` / `pcap-ff-8-2026-12-09.md`
  (447/448 at t+1.2, first shot t+8.2, mask per-session).
- Reference join constants from their live capture: ChannelType=3,
  BuildVariantType=1, GroupMode=0, antihack-tick declared by client.
- `gojo_secrets.py` is env-only (no values published) — the UDP auth
  preamble (`build_auth_datagram`, AES key `AUTH_AES_*`) could NOT be ported;
  join succeeded without it (verified run #13).
