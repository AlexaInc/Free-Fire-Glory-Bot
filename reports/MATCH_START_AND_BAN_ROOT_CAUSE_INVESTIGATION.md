# Match-Start & Account-Ban Root-Cause Investigation

**Project:** AlexaInc/Free-Fire-Glory-Bot (HAZU BOT)
**Date:** 2026-12-11/12 (Asia/Colombo)
**Status labels:** `CONFIRMED` = directly evidenced; `INFERRED` = strong circumstantial evidence; `UNKNOWN` = not determinable with available data; `NOT TESTED` = proposed but not exercised.

---

## 1. Executive summary

Two failures were investigated: (A) matches never start after matchmaking (`2001 seq 0`, no own-state, round never plays), and (B) accounts being banned with Garena reason **"protection bypass"**.

- **Match-start (A):** The client-side loading-end signal (cmd899) was being sent as a *single frame with parameters that match only an unproven guess* (`msg_key=104, layout=nr, so=0, oid=None`). A public reference implementation that claims PCAP-verified OB55 behavior sends **two** cmd899 frames with different parameters (`msg_key=0x60, layout=ru, so=2, oid=2` and `oid=8`) and **retries every 8 s until the server's own-state (S2C cmd2001 `00 02 <slot>`) arrives**. This delta has been implemented (`c2a7506`) and is under live verification. The server has never been observed sending us inbound JOIN_MATCH(100)/130, and the loading-end frame shape is the leading `INFERRED` cause. A speculative GS-gateway envelope experiment (empty `Proto_GS_JOIN_READY/START_GAME_READY` payloads) produced **no server effect** and was defaulted OFF.
- **Bans (B):** All **6/6** observed bans share one signature: they occur **exactly at a full MajorLogin** (cold cache or forced-fresh), never on cached-token logins (0 bans), and each is immediately preceded by a **failed pre-login EventLogger (NLE) upload** — the real client's `SendBeforeLoginEventLog` runs before MajorLogin and ours fails (HTTP 404/503). Root cause is `INFERRED (high confidence)` as *MajorLogin without the client's protection telemetry stream*. Safeguard implemented (`d2ff814`): MajorLogin is withheld while pre-login NLE fails (break-glass `HAZU_FORCE_LOGIN=1`).
- **4-player squad:** Only **3 eligible non-banned NA accounts exist in the pool** (the 4th, `8558962410`, is system-banned). Banned accounts are excluded at autoload with no duplicates; the squad gate adapts 4→3 so matchmaking never stalls. Restoring 4 players requires a **new, legitimately obtained NA account** (no rotation/evasion performed).

---

## 2. Decompiled IL2CPP findings

**Artifact:** `https://huggingface.co/buckets/hansaka01/songs/resolve/libil2cpp.so.c?download=true`
**Verified:** HTTP `x-linked-size = 391,001,054` bytes; local file `/home/user/libil2cpp.so.c` has identical size and identical first 2047 bytes (HTTP Range fetch compared byte-for-byte) → `CONFIRMED` same artifact. Whole-file sha256 differs from the xet ETag (xet ETags are not whole-file hashes — not a mismatch signal).

| Finding | Label | Evidence |
|---|---|---|
| `RUDP_C2S_LOADING_END = 899` (enum field f18028, t2713 `NPNHDBONNAC`) | CONFIRMED | metadata decode (1-byte/2-byte default rule), matches REF/ZX |
| **No per-message protobuf body class exists** for loading-end/join-match | CONFIRMED | full typedef scan (43,627 typedefs) — nothing named for these messages |
| Two registration tables map `msg_id → X` incl. `(100,…)`, `(130,…)`, `(447,…)`, `(448,…)`, `(899,8710)` | CONFIRMED | decompile `FUN_09442f10` call sites @155264–156634 (1,733 registrations) |
| Meaning of the second value `X` in registrations | UNKNOWN | not a typedef (NTD=43,627 < 37,041), not a field name (semantic garbage), not a stringLiteral (garbage); `FUN_09443ccc` stores it in a dict keyed by msg_id |
| Inbound-control whitelist `{2,3,4,5,6} ∪ {100} ∪ {130,447,448}` | CONFIRMED | `FUN_08517c9c` @8869348: `param_1 != 100 … param_1 != 0x82 … param_1 - 0x1bf` |
| `0x383` (899) never appears as a standalone immediate | CONFIRMED | word-boundary grep = 0 hits → id comes from tables/metadata, not inlined |
| Il2CppDumper cannot process this .so | CONFIRMED | `System.OverflowException` in `Elf64.PlusSearch`, "This file may be protected", exit 134 — method bodies not extractable this way |
| String names (`NotifyGsLoadingEnd`, `GS_START_GAME_READY`, …) appear in decompile | REFUTED | 0 hits — names live only in `global-metadata.dat` |

**Registration-table excerpts (decompile lines):**
```
FUN_09442f10(lVar3,100,0xee,…)      # msg100 JOIN_MATCH
FUN_09442f10(lVar3,0x82,0xfa,…)     # msg130 JOIN_MATCH_FINISHED
FUN_09442f10(lVar3,0x1bf,0x90b1,…)  # msg447 PREPARE
FUN_09442f10(lVar3,0x1c0,0x90b2,…)  # msg448 POST
FUN_09442f10(lVar3,899,0x2206,…)    # msg899 LOADING_END  (table B only)
```

## 3. Relevant classes and method references (metadata, CONFIRMED)

- **t6305 `Proto` (gateway/GS ids):** `GS_READY=14, UGC_DEBUG_GS_READY=16, GS_START_GAME_READY=18, GS_JOIN_READY=20, GS_CLOSE_GAME=30, ROOM_MATCHSTATS=32, START_CROSS_MAP_MATCHMAKING=34, …`
- **t6300 `Proto` (lobby ids):** `START_GAMESERVER=2, JOIN_GAMESERVER=6, NOTI_DROP_MATCH=16, …`
- **UIInGameScene (t12519):** `NotifyGsLoadingEnd` m36512, `CheckStreamReady` m36510, `OnJoinMatchFinished` m36682, `OnPreloadLoaded` m36690
- **GameFacade (t12418):** `Send` m35104, `SendServerRequest` m35139, `IsGatewayGS` m35458, `OnMatchSuccessLoading` m35093, `IsPlayerReadyNeedDelay` m35279
- **EventLogger:** `SendBeforeLoginEventLog` (pre-login), `SendCachedLogs`, failure literal `@EventLogger Log Sent Failed` — the client's data-upload system feeding `NetworkLogServerAddr` per region (see `IL2CPP_CLIENT_BEHAVIOR.md`).

## 4. Public projects discovered (Phase 2)

| Repository | Language | License | Reproducible claims | Applicable parts |
|---|---|---|---|---|
| `https://github.com/shanistoregit4/Br_udp` | Python | **None (all-rights-reserved — research-read only)** | README claims live survival tracking, but source shows completion = UDP inactivity timeout (8 s) — **not proof of round start** | `message_ids.py` (same lineage as REF), cmd101 ack `01 00`, join-match reply flow |
| `https://github.com/mdabbirpagladoraimon-ctrl/autoshoapiv2.06` (see also DeepWiki page) | Python | **None observed (API rate-limited on follow-up) — research-read only** | Source contains PCAP-verified claim for cmd2001 schema; aborts matches with no cmd2001 sync after 65 s (self-consistent, honest failure handling) | **Adopted reference:** `_emit_startup_burst` — dual cmd899 + retry; own-state decoder (`00 02 <slot>`); cmd103 = match end; cmd101/2 acks |
| `https://github.com/HamZyy4/FFTCP` | Python | not retrieved (repo API404 at query time) | TCP chat/squad only (ports 39801/39699) | squad/0500 packet handling only |
| `https://github.com/rsmithon88/ffkingbot` | — | — | **Repo404 (deleted/private)** — description archived from search index only | none (unavailable) |
| `https://github.com/AyoubMG16/MizX` | Node.js | not retrieved (API rate-limited) | Explicitly documents that the live binary protocol **cannot** be reproduced from static analysis; JSON mock only | RE methodology reference; honest-limitations model |
| DeepWiki: `mdabbirpagladoraimon-ctrl/autoshoapiv2.06` | — | — | Architecture notes: match session lifecycle, RUDP skill channel, message-id catalog | cross-reference |

No project was copied. Only protocol *facts* (frame parameters, sequences) were extracted and re-implemented in our own code. No license permits redistribution → no code was reused verbatim.

## 5. Comparison of applicable implementations

| Element | Ours (before fix) | REF/ZX audit | autoshow (adopted) |
|---|---|---|---|
| cmd899 count | 1 frame | 1 frame | **2 frames** (oid 2 + 8) |
| msg_key | 104 (0x68) | 104 (0x68) | **96 (0x60)** |
| layout | `nr` (no oid/len fields) | `nr` | **`ru` (oid+len fields present)** |
| so / flags / oid | 0 / 1 / None | 0 / 1 / None | **2 / 1 / 2 and 8** |
| body | empty | empty ("phone-unproven" comment) | empty |
| retry | none | none | **every 8 s until S2C2001 own-state** |
| startup order | thunder → cmd2-ack(`01 00`) → sharma → 899 | same | thunder →0.25 s → cmd2-ack(`01 00`) →0.35 s → sharma →0.25 s → **899×2** |
| own-state proof | "no own-state after 15 s" warning | — | S2C2001 `content[:2]==00 02` + slot + coords; phases island (Y≥800k) / plane (s1==3) |

## 6. Testing methodology

- **Offline:** 21 test files, executed directly; gate = process exit code (`FAILF=0`). New/updated: `test_loading_end` (25 checks), `test_gs_handshake` (4), `test_login_guard` (5).
- **Live protocol:** never stop mid-match — wait for `Match Closed` in the process log + confirm no new `MATCH FOUND` before kill; restart; observe `MATCH FOUND → loading-end → own-state/2001 → round` sequence in log.
- **No packet-send logs as proof:** acceptance = server's own-state (S2C cmd2001 with `00 02 <slot>`) + match actually progressing (idle/movement/closed-by-server), per instruction.

## 7. Actual live-test results

| Run | Build | Result |
|---|---|---|
| 16:12–16:36 (`na-parity`) | `44dd319` clock+parity | MATCH FOUND; `[CLOCK]`×4; `2001 seq 0`×60; `no own-state after 15s`×4 → **round never started** |
| 16:36–17:01 (`na-parity`) | `44dd319` | same stall |
| 17:01–17:27 (`na-parity`) | `44dd319` | same stall |
| 17:27–17:52 (`na-gs-handshake`) | `95e92a0` guard+GS envelopes | Guard ✓ (613 excluded, squad 3/3, gate→3); GS `join-ready(20)`/`start-game-ready(18)` sent ×3 — **no server reaction; no inbound 100/130; zero cmd2001 frames (worse than before)** → GS envelopes ineffective/speculative |
| 17:53–18:17 (`na-gs-handshake`) | `95e92a0` | stalled match; post-match squad invite wedge (1/3, cycle spam) → clean restart |
| **18:17–… (`na-899pair`)** | `c2a7506`+`d2ff814` (dual-899 + login guard) | **PENDING — see §8 for result** |

## 8. Match-start failure root cause

**What is CONFIRMED:**
1. The server never sends us inbound JOIN_MATCH(100) or JOIN_MATCH_FINISHED(130) in live runs (`cmds[3×N,2×1,1×1]`, counters unconditional) while our handlers for both exist.
2. Our loading-end (cmd899) frame parameters differed from the only public implementation with verifiable failure semantics (autoshow): single vs dual frame, `msg_key` 104 vs 96, `nr` vs `ru` layout, no oid, no retry.
3. cmd899 has no metadata body class → empty body is correct in both implementations; the **header/framing and delivery pattern** are the difference.
4. The speculative GS functional-connection envelopes (`{1:20}`, `{1:18}`, empty payload) produced no observable server response (no inbound, no error, and cmd2001 keepalives vanished).

**Root cause (INFERRED, medium-high confidence):** the server's match-start pipeline requires a *correctly framed, repeated* loading-end signal (and possibly its ack path) before it will issue JOIN_MATCH/130 and begin the round; our previous single mis-framed 899 was silently ignored.

**Status:** fix implemented in `c2a7506` (dual 899 `key0x60/ru/so2/oid2+8` + 8 s retry until own-state; startup pacing). Live confirmation **pending/see §12**.

## 9. Account-ban root cause

**Ban inventory (all 6 in `accounts.json`, all `ban_source=majorlogin`, all `ban_reason=protection bypass`):**

| uid | region | created | banned_at | trigger context |
|---|---|---|---|---|
| 8554494183 | BD | 12-11 11:38 | 12-12 01:11:35 | full MajorLogin event (log since rotated) |
| 8554281632 | BD | 12-11 10:42 | 12-12 10:53:13 | cold-start MajorLogin (squad autoload) |
| 8554422489 | BD | 12-11 11:18 | 12-12 10:53:13 | ″ (same second —4/4 of that squad) |
| 8554422905 | BD | 12-11 11:18 | 12-12 10:53:13 | ″ |
| 8554449011 | BD | 12-11 11:25 | 12-12 10:53:13 | ″ |
| 8558962410 | NA | 12-12 13:44:55 | 12-12 16:10:44 | forced-fresh login test (account was playing 2 min earlier) |

**Pattern (CONFIRMED):**
- **Every** ban occurred at a **full MajorLogin** (cache miss / force_fresh). **Zero** bans on cached-token logins (the 3 surviving NA accounts re-logged via cache repeatedly).
- Each ban is immediately preceded by a **failed pre-login EventLogger (NLE) upload** — our `network_log_event` attempts `NetworkLogEvent`+`LogEvent` and receives HTTP 503 (this egress) / 404 (fallback host).
- The real client sends `SendBeforeLoginEventLog` **before** MajorLogin (CONFIRMED from decompile/doc).
- The 10:53 event banned 4/4 accounts in the same second → systemic at the login operation, not account-specific behavior.

**Root cause (INFERRED — high confidence):** *MajorLogin performed without the client's pre-login protection telemetry (EventLogger/NLE) is interpreted by Garena's protection service as a bypass attempt → instant "protection bypass" ban.* Confidence high because the temporal correlation is exact (6/6) and the mechanism matches the real client's documented behavior; **server-side logic remains UNKNOWN** (not observable). Alternative contributing factors (UNKNOWN, not dismissible): synthetic device fingerprint (`get_device_for_account`), payload drift, IP reputation.

**Safeguards implemented (CONFIRMED, `d2ff814`):**
1. `process_account_uid_pass` fresh path now **awaits** the pre-login NLE upload (10 s timeout); if it fails, **MajorLogin is withheld** with a clear error (`[LOGIN-GUARD] … MajorLogin withheld`). Override: `HAZU_FORCE_LOGIN=1` (break-glass only).
2. Cached-token login path untouched (0 bans observed there).
3. Launch guard (`95e92a0`): banned accounts never enter squads; banned state only written by the system quarantine path (never hand-edited).
4. No account rotation, no device spoofing, no ban-state edits performed — per instructions. Affected accounts remain stopped.

**Immediate operational note:** until NLE works (URL/headers/egress — pending user-side home-IP curl result), any *cold* login will be withheld by the gate. This is intentional: a withheld login costs availability; a MajorLogin without telemetry risks the account.

## 10. Confirmed fixes

| Commit | Fix | Tests |
|---|---|---|
| `95e92a0` | Squad launch guard: banned excluded via `_swap_banned_accounts` (pool-seeded `taken` prevents duplicate members), dead slots dropped, squad gate 4→3 (no stall) | dry-run:613→dead, squad of3; suite green |
| `c2a7506` | Dual cmd899 (`0x60`/`ru`/`so=2`/`oid=2+8`) +8 s retry until own-state + startup pacing; GS envelopes default OFF | `test_loading_end` 25/25 |
| `d2ff814` | Login guard: no MajorLogin while pre-login NLE fails | `test_login_guard` 5/5 |
| `c2a7506` (tests) | `test_eventlog` source-marker updated to gate semantics | suite **21 files FAILF=0** |

## 11. Remaining blockers

1. **Live round-start acceptance** — dual-899 build must show S2C2001 own-state + a playing match (§7 last row). **Currently blocked one step earlier: squad invite delivery.**
   - **Evidence (FRAME_LOG, na-899pair2):** all inbound `05`-prefix team frames (122× len15, 4× len23) arrive **only at the leader**; members receive **zero** `05` frames → the server does not route the leader's invites to the members.
   - **Decoded server replies (protobuf):** every invite → `{1: <session-varint f2bfe7a648>, 2: 2}` (×122); every create_team → `{1: <same session varint>, 2: 5, 4: 41, 5: <6B>}` (×4). Result codes 2/5 have **no legend**: `ErrCode` t6306 only defines SUSS=0/ROOMFULL=16 → **UNKNOWN semantics**.
   - **Timeline:** delivery worked at 17:27 and 17:45 (TEAM-IN receipts in log); failed from 18:18 onward, after the previous process emitted a minutes-long ~4/s invite storm (thousands of invites) before being stopped. `INFERRED (medium): server-side team-operation cooldown/rate-limit on these accounts or a stale leader room`. An 11-minute rest did not clear it; an invite-round backoff (`5712bcd`) now prevents re-hammering while it clears.
   - REF contains an orphaned `send_op31` (`{1:31,2:{1:group_id}}`) that is never called — semantics unknown, **not adopted** (no speculative packets).
2. **4-player squad:** pool contains exactly 4 NA accounts, 1 banned → only 3 eligible. Restoring 4 requires a **new legitimate NA account** (added through the sanctioned add-account path *after* NLE works). No bypass attempted; banned account reported ineligible.
3. **NLE upload failure (404/503)** — blocks cold logins (by design now) and is the inferred ban link. Needs endpoint/header verification from an unblocked network (user home-IP curl pending) or a client packet capture.
4. **Post-match invite wedge** (1/3 join, sub-second cycle spam) observed once — restart cleared it; root cause not investigated (no code change made).
5. **Registration `X` semantics + msg899 body** — metadata cannot resolve; Il2CppDumper blocked by protection; full method bodies need a working decompile-to-code mapping (future: config force-version/ManualPlusSearch with verified registrations, or Ghidra literal-string tracing).

## 12. Commit hashes and test results

```
44dd319 telemetry (pushed)
95e92a0 GS handshake + launch guard
c2a7506 dual cmd899 reference frames + retry; GS default OFF
d2ff814 login guard (MajorLogin withheld without NLE)
```
Test suite: **21 files, FAILF=0** (test_loading_end 25/25, test_login_guard 5/5, test_gs_handshake 4/4, test_eventlog 19/19, test_network_log 21/21).

**Live verification of `c2a7506` (na-899pair, pid 76102, started 18:17:35):**
BLOCKED before match-start by a squad invite-delivery failure — the leader's
`invite_player_in_team` frames produce **zero** `TEAM-IN` receipts on the
members (0 receipts in 8+ min; the last working run accepted within 2 s).
Client-side squad code is byte-identical to the working run (`95e92a0`);
the failure began after the previous process's post-match invite storm
(hundreds of invites at 4/s for minutes) — **INFERRED (medium): server-side
team-action cooldown/shadow state on these accounts or a stale leader room**.
Not a loading-end regression (no match was ever reached). Awaiting cooldown
clear or a fresh leader room; see §11.

## 13. Final recommendations

1. **Do not run cold/force-fresh logins** until NLE is fixed; keep tokens warm; treat `HAZU_FORCE_LOGIN=1` as emergency-only.
2. **Fix NLE delivery** (verify `NetworkLogServerAddr` URL/headers from an unblocked network; the client's `SendBeforeLoginEventLog` must succeed before any MajorLogin).
3. **Obtain a 4th legitimate NA account only after #2** — otherwise it will share the same fate.
4. Keep the dual-899 + retry as the loading-end implementation; retain GS envelopes as env-gated experiments only (default OFF).
5. Capture a real phone match-start (proxy/tcpdump) if available — it would collapse the remaining UNKNOWNs (899 header on the wire, JOIN_MATCH trigger) in one shot.
6. Continue the never-stop-mid-match restart protocol for all live tests.

## 14. Evidence excerpts

```
[LAUNCH-GUARD] 3101807266: banned ['8558962410'] has no clean replacement -> squad of 3
[LAUNCH-GUARD] squad gate -> 3 (banned excluded)          # 95e92a0 live, 17:27:22
[GS] join-ready(20) sent ×3 / [GS] start-game-ready(18) sent ×3   # 17:27:40 — no effect
[QUARANTINE] 8554422905 flagged banned (reason=protection bypass) via majorlogin  # 10:53:13 ×4
banned_at=2026-12-12T16:10:44 ban_source=majorlogin ban_reason=protection bypass # 613
[LOGIN-GUARD] guardtestuid: pre-login telemetry (NLE) failed - MajorLogin withheld … # test
```

_Generated as part of the full investigation; update §7/§12 with the na-899pair live result._

## 15. Invite-delivery failure: packet-level divergence (CONFIRMED,2026-12-12 evening)

Frame capture (`HAZU_FRAME_LOG=1`) from the working runs and the failed run,
parsed with the project's own protobuf decoders. The divergence is at the
**`create_team` reply**; everything downstream follows from it.

| Frame | WORKING (13:45–17:26, three logs, all formations) | FAILED (18:38+, na-899pair2) |
|---|---|---|
| create_team reply | `{1: owner_uid, 2:5, 4:1}` + **582 B frame = full room object** (owner, region "NA", member entries with nicknames) | `{1: owner_uid, 2:5, 4:41}` (mostly) / `4:40` + **23 B** `{5:{3: <unix>}}` — no room, no members, no team code |
| invite ack at leader | `{1: leader, 2:5, 4:2}` len15, one per invite | `{1: leader, 2:5, 3:2}` len15, paired at invite cadence |
| invite push to member | `{1: member, 2:5, 4:3}` **476 B room object** → TEAM-IN + accept, <1 s | **never** (members receive zero `05` frames) |
| cmd40/41 frames | **0 across all three working logs** | every formation |

Timeline of the divergence (same process, same code, no commit in between):

- 17:45:07 — last successful formation (cmd1/582 B, both accepts <1 s).
- 17:45:50–18:10:51 — match #2 runs with no own-state, squad restarts ×6, no invites sent.
- 18:10:51 — `Match Closed` ×3 (server-side close, no settlement).
- 18:10:53 — next formation: **first failure**; from here every create → cmd41 and every invite → `{3:2}`; the invite storm (18:10:54→) is a consequence, not the cause.

Counter-evidence (kept honest): in `na-parity` the formation **2 s after its own
match-#2 `Match Closed` (17:01:33) succeeded (cmd1)** — so "match closed
abnormally" alone is **not sufficient**; the residual factor between17:45:07 and
18:10:54 is **UNKNOWN** (candidates: gs-handshake run's GS20/18 frames during
matches, the 3-vs-4 squad difference, or server-side room state; cmd41's
`{5:{3: unix}}` reads like a room lease — two fixed values1797270948/1797270953
(≈+46.8 h) differing by5 s, set once, unchanged across36 min of replies).

Correlations that confirm the reading: the `{3:2}` stream stopped within seconds
of pausing the squad (19:32:40), matching its per-invite cadence; zero
`Sent invites` after pause.

Next discriminating test (queued): single `create_team` from a **non-leader**
account — cmd1 ⇒ leader-specific stale room; cmd41 ⇒ account-group-wide state.

##16. NLE failure: endpoint availability probe (19:35–19:36, this egress)

Requested checks — DNS, TLS, connectivity, request errors:

| Check | Result |
|---|---|
| DNS | all resolve: `nanetwork.ggblueshark.com`→128.14.204.138, `sgnetwork`→202.81.99.205, `bdnetwork`→148.222.66.91, `clientbp`→148.222.66.36/.29, `loginbp`→148.222.66.9/.2 |
| TLS | valid certs (`ssl_verify=0`) for all except **`bdnetwork.ggblueshark.com` → curl rc60, hostname mismatch** (real endpoint defect for the BD pattern host) |
| TCP connect | fast (0.003–0.07 s) — edge/LB reachable |
| HTTP GET/POST/HEAD | **every Garena HTTP host returns identical HAProxy `503 Service Unavailable`** ("No server is available to handle this request.", body md5 `ff4ed829ffd04e9c6095842b07d11f09`), incl. `loginbp/Ping`, `loginbp/MajorLogin`, `clientbp/`, `nanetwork/NetworkLogEvent`, both `NetworkLogEvent` and `LogEvent` paths |
| Controls | `example.com`=200, `api.github.com`=200 in0.05 s — egress is **not** blanket-broken |
| Plain HTTP (:80) | connection failure (`http=000`) |
| Game TCP gateways | alive (bot sessions `202.81.106.94:39699` still exchanging frames) |

**Finding (CONFIRMED at LB level):** NLE fails because the whole Garena *HTTP API
tier* (LoginBP / ClusterBP / NetworkLog) returns a load-balancer-level503 to
this egress IP — request format is irrelevant; DNS/TLS/TCP are fine. Earlier
today `clientbp/NetworkLogEvent` returned **404** (backend up, path absent), now
**503** — the HTTP tier's answer to this IP changed during the session.
**UNKNOWN:** per-IP/geo policy vs upstream outage — distinguished only by the
pending home-IP curl (same URLs from your home network: 200/404 ⇒ this egress
IP is de-prioritized;503 ⇒ upstream). Note `bdnetwork` needs a cert fix
regardless. Ban-RCA relevance: fresh MajorLogin also passes through this tier
(16:10 ban proves it was reachable earlier); the `d2ff814` safeguard withholds
MajorLogin whenever NLE fails, which now includes this blanket503.

##17. External repo evaluation: Itz-Jahid-X/JXE-GLORY-V3.2 (fetched19:25)

Checked against this project's three priorities (facts only — **no license
file**, so all-rights-reserved; no code adopted):

- **Lineage:** same JXE code family (`create_team`/`invite_player_in_team`/
  `accept_team_invite`/`_parse_team_roster`/`_handle_team_invite` byte-identical
  to ours; README says "V2"). `TEAM_SIZE=4` default, optional `USER_GAME_UID`
  fourth invite.
- **Invite wall:** it sends the **same create/invite packets** and has **no
  handling of cmd40/41** create replies (grep `==40/==41` → none); it waits0.8 s
  for `team_code` then invites anyway → it would hit the **same** delivery wall.
  Differences are robustness-only: `team_creating` flag + reject stale roster
  packets during creation, batched invite writes, `TEAM_INVITE_CYCLE_WAIT=0.12`
  (more aggressive than our0.2+backoff — would spam harder).
- **Match start:** no cmd899 at all (`message_ids.py` defines
  `899: RUDP_C2S_LOADING_END` but `br_engine.py` never uses it); startup =
  frame94/cmd447 + frame90/cmd448 with its own payload; has the cmd2000 clock
  and own-state waiting like ours. No GS handshake. So it does **not** contain a
  round-start fix beyond what `c2a7506` already implements from the
  PCAP-verified reference.
- **Login/ban:** no pre-login NLE/SendBeforeLoginEventLog at all — straight
  `MajorLogin` (consistent with the pattern our ban RCA flags as risky), plus an
  optional `/Ping` keepalive (payload = `u64 acc_id + u64 now_ms`, Bearer,
  `ENABLE_HTTP_PING=True`); ban detector looks for the same
  `'protection bypass'` string we saw on613. No evidence in-repo that its fresh
  logins avoid bans.
- **Verdict:** not a source of a fix for the invite wall or round-start; useful
  ideas only (stale-roster gating, `/Ping` payload facts). A live run was
  **deliberately not started**: it would send identical invites during the
  suspected cooldown (spam), race the same accounts' sessions with the running
  process, and its repo has no license. Squad was paused instead at19:32:40
  (`/api/team/action pause`,4 affected) — invite traffic0 since, sessions alive.

## 18. Leader-swap discriminator — wall is group-wide, not leader-specific (2026-12-12 19:46)

**Experiment (deterministic, zero invite spam beyond the bounded loop):** team file reduced to {473, 548} → leader becomes the second-smallest uid = **19408740922 (40922)** (2327/473 excluded), fresh squad formation by a different account.

**Result:**

| | leader 2327 (na-899pair/pair2) | leader 40922 (this test) |
|---|---|---|
| create reply | cmd41 ×16, then cmd40 ×17 | cmd40 (19:46:24), cmd41 (19:51:52) |
| reply shape | len23 `050000001208…100520292a0618…d906` | len23 `…100520282a0618…d906` / `…2029…` |
| invite reply | `{3:2}` (+`{3:7}` later) | `{3:2}` AND `{3:7}` (both) |
| member 548 05-frames | **0** | **0** |
| TEAM-IN | 0 | 0 |

- `f5={3:ts}` values observed: 1797270948 / …953 / …955 / …959 → all ≈ **2026-12-14 17:55:48–59**, varying per (account, cmd) pair with ±5s jitter — NOT a per-create TTL, NOT any account's token expiry (NA tokens expire 12-12 21:44, decoded from JWT), NOT the group-id clock. Origin UNKNOWN (recorded, not guessed).
- **Conclusion:** swapping the leader does not lift the wall → the stale-room/stuck-leader hypothesis is REFUTED. The blocking condition is **shared at squad/group scope (or wider)** across all three NA accounts. Client bytes are unchanged from the working state (§15), so the divergence is server-side state reached after match#2's close (18:10:51), with parity's formation (§15 counter-example) as the standing contradiction (residual factor: GS frames / 3-vs-4 squad / match-server difference — unresolved).

**Current state:** squad restored to original 4-account file (guard → squad of 3, banned 613 excluded), process `hazu-bot-live-na-squad3` **PAUSED with 0 invites sent** (anti-spam). Next decisive step identified: extract the client's error legend for gateway codes 40/41/43 and the `{3:2}`/`{3:7}`/`{3:5}` semantics from the decompile (libil2cpp strings + handler code), which should reveal the exact blocking condition and any "leave room" operation.

## 19. Gateway error legend for codes 40/41/43 — client-side proof chain (2026-12-11)

The "next decisive step" from §18 is done for the **40/41/43 toast texts** (the `{3:x}` reply-field semantics remain, see end). Everything below is decoded from the shipping build itself: ELF `libil2cpp.so` (md5 `fff935b8…`) + `global-metadata.dat` (md5 `c8f82af2…`, v31) + `loc_en_idx.*.dec` — no numeric inference.

### 19.1 `loc_en_idx` file format (fully decoded)

```
hdr 8×u32 = [1, 0x155d9, 0, 0x9f7, 0x9f7, 0x56000, 0x273bb0, 0x30000000]
[0x20, 0x55780)  = 87,512 packed entries {u24 valueOffset, u8 valueLength}   (value base = hdr[5] = 0x56000)
[0x56000, EOF)   = value bytes, entries concatenated in order (values continue past hdr[6]=0x273bb0 to ~0x2CA000)
entry[i] value   = dec[value_base + off : + len]
```
Verification: entry0..N offsets are exactly cumulative (off[i]+len[i] == off[i+1]) for the whole run; every slice is clean printable English. Count 87,512 ≈ header count 87,513 (one trailing/empty slot).

### 19.2 Which enum carries gateway codes 40/41/43 (metadata proof)

- Enum **`.ErrCode`** = typeDefinition **1810** (global namespace), fields **9839–9956 (118 members)**; each member is a FieldDefinition whose FieldDefaultValue (table hdr[16], stride 12) stores the constant in the default-value blob (hdr[18]) as **LEB128 + zigzag** (`value = (v>>1) ^ -(v&1)`), ddIdx = byte offset.
- Decoded constants:

| member | field idx | ddIdx | blob byte | **value** |
|---|---|---|---|---|
| `ErrCode_CANNOTJOINSELF` | 9880 | 6848 | 80 | **40** |
| `ErrCode_CANNOTJOINOTHERREGION` | 9881 | 6849 | 82 | **41** |
| `ErrCode_PRIVATEGROUP` | 9883 | 6851 | 86 | **43** |

(sanity: `ErrCode_SUSS`=0 at dd6808; `ErrCode_INVITEEALREADYINROOM`=20… values re-derive exactly from the zigzag stream.)

### 19.3 i18n keys (stringLiteral table)

`T_20_A_CANNOTJOINSELF` = literal **24703**, `T_20_A_CANNOTJOINOTHERREGION` = **24702**, `T_20_A_PRIVATEGROUP` = **24718** (32 `T_20_A_*` literals total, indices 24699–24730). Every `T_20_A_` suffix is an error/tip name; the team-toast run maps1:1 onto ErrCode member names.

### 19.4 Toast texts (loc entries)

Entry index ↔ key-suffix correspondence proven by the team-toast run being contiguous **and internally sorted by key suffix** plus ≥15 independent semantic matches (e.g. entry7668 `MAPINVALIDFORSOMEMEMBERS` = "Team has selected a map …(MM20)", entry7669 `NOTGROUPCAPTAIN` = "Only team owner can switch settings", entry7670 `OFFLINE` = "Friend is offline, unable to form team").

| code | enum member | loc entry | **English toast** |
|---|---|---|---|
| **40** | `ErrCode_CANNOTJOINSELF` | 7655 | **"Cannot send request to a team which you are already in"** |
| **41** | `ErrCode_CANNOTJOINOTHERREGION` | 7654 | **"Cannot join team from another region"** |
| **43** | `ErrCode_PRIVATEGROUP` | 7671 | **"Team is private, unable to receive join requests"** |

Neighbors confirming the ordering (entry: value): 7653 BE_KICKOUT_TIPS "You have been removed from the team by the leader", 7656 CANNOTKICKSELF "You cannot kick yourself out", 7657 CD "Too frequent inputs, please try again later", 7659 CREATEPLAYERFAIL "Join team unsuccessful", 7660 DIFFERENTGROUPS "Already in a team, unable to join other team", 7664 JOINNONEXISTENTGROUP "Team does not exist", 7672 PUBLIC_SWITCH "Team is now public, able to receive join requests from players".

**Operational reading for the wall (§15/§18):** a *private* squad (43) rejects join requests; a member already in the squad (40) cannot be re-invited; cross-region members (41) cannot join. Combined with §15's invite-reply `{3:2}`/`{3:7}`, the blocking condition is consistent with group privacy/region state, not leader state (§18 stands).

### 19.5 Proof chain & the one soft link

PROVEN: (1) code → enum member (§19.2, metadata constants); (2) member name → i18n key `T_20_A_<NAME>` (literal exists, name identity,32/32); (3) key → loc entry (ordering + semantics, §19.4); (4) entry → English text (direct read).
SOFT LINK (marked, not inferred as fact): the in-code construction `key = "T_20_A_" + ErrCode-name` — no prefix literal and no `mov w0,#<litIdx>` literal-resolver site exists in the ELF (literals in this build are NOT passed as immediates; `0x8821834/0x88218e8` = method-pointer/iFix-proxy lookup keyed by method index or TypeRef token, count = method table). Construction is most likely `enum.ToString()` reflection + config prefix. The three keys exist as literals and the value mapping is proven; only the exact source line of the concatenation was not pinned.

### 19.6 Repro notes / dead ends (do not re-try)

- Default-value blob: ddIdx = **byte offset**, value = **LEB128 zigzag** — plain-int, stride-N, and `dd*stride` reads all give garbage.
- `loc` keys are NOT plaintext anywhere (grep whole XAPK incl. asset pack = 0 hits); keys are not stored in the `.dec` either (the [0x273bb0,0x2c9bb0) region is more English value text, not an index).
- No odd (tag5-handle) relative relocs; no `movk w0,#0x4000,lsl#16` handle-form sites (3 hits, none preceded by odd movz) → dump-build slot/handle mechanism does not exist in this ELF.
- `cmp wN,#40/41/43` tight clusters exist (25) but the checked ones are bounds-check/flag chains, not the toast dispatcher.

### 19.7 Still open

`{3:2}` / `{3:7}` / `{3:5}` invite-reply field semantics (proto decode) — next after this.

## 20. Ban review Day 1 — guard-gap corrections + probe state (2026-12-11)

Five-day deadline work (priority order: ban → in-match). Daily log lives in
`reports/PROGRESS_5DAY.md`; this section keeps the evidence record.

**Fresh-MajorLogin call-site audit (all paths):**

| Path | State before | State after (`e827ad9`) |
|---|---|---|
| `br_engine.process_account_uid_pass` (live uid/password — the only path used by the running bot; `[LOGIN] Guest` in live log) | guarded (`d2ff814`) | unchanged |
| `br_engine.process_account_token` (cached-token fast path OK; fresh path) | **unguarded**: NLE fire-and-forget (`ensure_future`) + **undefined `uid`** (latent NameError before any send) | awaited gate (10 s, withhold, break-glass) + `uid=str(oid)` |
| `guest_generator.create_one` registration (MajorLogin ×3) | **no NLE at all** | awaited gate before first MajorLogin via new `network_log_event_sync` (own loop + fresh httpx client) |
| `app.py` local `process_account_uid_pass` (only reachable from dead local loop) | unguarded | same gate added (defense-in-depth) |
| `br_engine.gl_major_login` / `app.py` task wiring | br_engine copy = **dead (0 callers)**; app tasks use `br_engine.account_loop_guest` | noted, no change |

**Probe state (2026-12-11, this egress, POST-empty + GET):** `nanetwork.ggblueshark.com`
(NetworkLogEvent/LogEvent/root) **503**; `loginbp.ppmainecoonghj.com` (Ping/MajorLogin)
**503**; `client.us.freefiremobile.com` **503**; `bdnetwork.ggblueshark.com` **000**
(connect fail; earlier TLS hostname mismatch); `version.ggwhitehawk.com/live/ver.php`
**200** (`remote_version=1.134.21`, `latest_release_version=OB55`); `example.com` 200.
Live bot log since last review: only cached-session logins; NLE attempts all failed
(503, later "server disconnected"); **no HTTP 200 for NLE in any workspace log** —
so the6/6 NLE-ban correlation remains **confounded** with egress-IP reputation
(the §16 home-IP discriminator is still the decisive test).

**Version compatibility:** live ver.php (reachable) supplies OB55/1.134.21; the
br_engine fallback tuple is stale (`OB55`/`1.132.21`) but only used if ver.php fails
(it did not). Cached account records carry `client_version:1.132.21` — recorded as
a drift observation, not yet evidence of harm (no ban attributed to it).

**Tests:** `test_login_guard` 17/17 (was5), `test_eventlog` 19/19 (marker updated to
the gate semantics), full suite **22 files FAILF=0**.

**Not claimed:** no ban "fix" — the guard prevents *our* risky logins; whether NLE
success actually changes ban outcomes cannot be verified from this egress and will
not be asserted without the home-network result (and, if later approved, one
sanctioned validation login — never fresh-account experiments).

**§20 addendum — home-probe discriminator (2026-12-11, user-run):** home network
(control `example.com` **200**) gets **503** on `nanetwork/NetworkLogEvent`,
`nanetwork/LogEvent`, and `loginbp/Ping` — identical to this egress. The §16
open question (per-IP vs upstream) is **resolved: upstream/regional tier outage**;
per-IP datacenter reputation is not the current cause of the503s. Ban-time state
differed (MajorLogin verdicts came through while NLE failed) — the NLE-ban link
stays INFERRED-high; **no ban fix claimed**. Evidence files: `uploads/summary.txt`,
`results.json`, `control.txt` (archived by user). Monitor: `reports/nle_monitor.log`.

## 21. Day 2 — official-client HTTP construction per endpoint (IL2CPP re-trace) + project alignment (2026-12-13)

**Scope.** Endpoints `nanetwork/NetworkLogEvent` + `nanetwork/LogEvent` (event-log
family), `loginbp/Ping` (presence), `loginbp` MajorLogin (guard context). All
findings below come from disassembly of the shipped `libil2cpp.so`
(md5 `fff935b8…`, v31 metadata shared with the dump) using a method→VA map of
**324,247 methods** (`re_common.py` v2). Labels: **CONFIRMED** = read from code
bodies/tables; **INFERRED** = strong structural inference, no direct read;
**UNKNOWN** = not statically extractable.

### 21.1 Complete call chain (CONFIRMED by body disasm)

```
sender (COW.EventLogger.SendNetworkEventLog@0x6cf3154 / SendBeforeLoginEventLog /
        SendEventLog / SendEventLogJson / SendFailedEventLog, + UIModel* request
        methods —133 dispatcher callers total, day2o census)
  → HttpManager request-enqueue @0x8b4e9a4 (identity INFERRED-strong: body =
      OverrideChannel@0x82c0288 → CreateRequest@0x8b4d800 → priority switch
      w29 {2→InsertUrgentKeepOrder@267895,1→Insert@267894,0→Append@267892}
      → HttpRequest.Start@267936; error path blr delegate code1.
      Note: RequestPost/RequestGet/CreatePostReq methodPointer table entries are
      literal 0x0 in this build (ground truth), so identity is body-based.)
  → CreateRequest @0x82c3ecc: URL = Uri.EscapeUriString(String.Concat(url, cmd))
      (NO inserted slash — config base carries it); body by reqDataType:
      1 → protobuf serialize into MemoryStream → byte[] @obj+0x28;
      2 → LitJson.JsonMapper.ToJson + Encoding.UTF8.GetBytes;
      null → no body. Optional HttpManager.Encrypt() when flag set.
      Header dict: NEW empty Dictionary @obj+0x30 + ProcessCustomHeaders@0x82c07e8
      (customHeaders only — no defaults injected here). Timeout floor10.0s.
  → HttpChannel queue (above) → HttpRequest.Start(token, releaseVersion)@0x82beb34
  → UpdateUnityWebRequestStateInternal @0x82be888: state field req+0x70,
      states0..4 (behavior-doc match):0→UnityHttpRequest.Start; poll
      get_isDone+IsExpired; IsUnauthorized→token-refresh invoke (w2=2);
      error→RecordIfHasError→state3→SampleTagTimeWithStringBegin(0xee,…)
      (dump op-log match)→InvokeOnFinished.
  → GCommon.UnityHttpRequest.Start(token, releaseVersion) @0x82c2b74 (328 insns):
      NEWOBJ UnityWebRequest..ctor(url, method) — method string = lit19224 "POST"
      (static handle decoded @0xad3d7e0 → (0xa0<<24)|(19224*2+1));
      NEWOBJ UploadHandlerRaw(body@this+0x28, bool=0) → set_uploadHandler
      (NO contentType argument; set_contentType never called);
      NEWOBJ GCommon.StreamingDownloadHandler → set_downloadHandler;
      SetRequestHeader ×3 fixed (see21.2) + dict loop over customHeaders;
      SendWebRequest@0x82c3068 → state=1.
  → OnEventLogSent @0x6cf2ad8 (382 insns): err≠0 → Debugger.Log →
      EventGatewayReportFailed{target,phone_carrier,client_ip,errors} →
      EventGatewayError{error,cnt} + GetNetworkName/GetClientIP/Enum.GetName;
      failed sends land in bounded CacheFailedLogs (PlayerPrefs) retry.
```

### 21.2 Request construction details

| Aspect | Official client | Label |
|---|---|---|
| URL | `EscapeUriString(configUrl + Enum.ToString())`; NLE URL arg = `[mgr+0xb8]→+0x40` = `GameConfig.NetworkLogServerAddr`; both `NetworkLogEvent` and `LogEvent` sent per flush | CONFIRMED (config fields + NLE tail disasm) |
| Method | `POST` (lit19224, passed to UnityWebRequest ctor) | CONFIRMED |
| Header 1 | `Authorization: "Bearer " + token` (String.Concat of static "Bearer " lit7124 + token arg) | CONFIRMED |
| Header 2 | `X-GA: v1 1` (statics decoded: lit38183 / lit49792) | CONFIRMED |
| Header 3 | `ReleaseVersion: <releaseVersion arg>` (lit20827 key; value = Start param) | CONFIRMED |
| Header 4..n | loop over per-request `customHeaders` dict (CreateRequest: new dict + ProcessCustomHeaders) | CONFIRMED mechanism; **contents for NLE/Ping UNKNOWN** (statics not absolutely addressed) |
| Content-Type | Unity `UploadHandlerRaw` default = `application/octet-stream` (no set_contentType in builder; no contentType ctor arg) | INFERRED-strong |
| User-Agent | Unity native default `UnityPlayer/<v> (UnityWebRequest/1.0, libcurl/8.5.0-DEV)` — no SetRequestHeader for it; no `User-Agent` literal in metadata | INFERRED-strong |
| `X-Unity-Version` | never set by the builder; literal absent from metadata | CONFIRMED-absent for this path |
| `X-GA-SV`, `Accept`, `Accept-Encoding` | not in the default set; would have to arrive via customHeaders | UNKNOWN for NLE |
| Body (event log) | `HTTP_EventLogReq` protobuf {1: event_type varint, 2: event_payload JSON-string} (reqDataType=1 branch); optional AES `Encrypt()` when flag set | CONFIRMED wire schema; encrypt flag for NLE UNKNOWN |
| Version field | `ReleaseVersion` header value flows as the `Start(token, releaseVersion)` param (GetToken/UpdateTokenInfo) — same config `ReleaseVersion` | CONFIRMED |
| Triggers | NLE: EventLogger send paths (+`LogConnectNotiFail`); LogEvent: same flush family; **Ping(4)**: `COW.UIModelConnectionReport.OnDectectionTaskFinished@165205` (cmd = `Enum.ToString().ToLower()` — lowercase applied on this sender only); MajorLogin: `COW.UIModelLogin.RequestLogin@170821` (dispatcher caller) | CONFIRMED (caller census) |

**Invalidated results (do not reuse):** the earlier "UnityWebRequest write-API has
zero callers" conclusion came from a 4-slot map drift (Firebase.Platform left
unmapped in v1); corrected VAs: `SetRequestHeader@0xa236520` (callers:
UnityHttpRequest.Start ×4 sites), `SendWebRequest@0xa236068`,
`set_uploadHandler@0xa2355a4`, UWR `.ctor@0xa2351f8`.

### 21.3 Official vs project comparison (NLE/LogEvent family)

| Component | Official-client evidence | Current implementation | Difference | Required correction | Label |
|---|---|---|---|---|---|
| URL | `Concat(base, name)`; base from `NetworkLogServerAddr` (trailing slash) | `_network_log_hosts` rstrip('/') + `'/' + path` → identical output | none | none (pinned by test) | CONFIRMED |
| Method | POST | `client.post` | none | none | CONFIRMED |
| Authorization | `Bearer <token>` | `Bearer {jwt}` | none | none | CONFIRMED |
| X-GA | `v1 1` | `v1 1` | none | none | CONFIRMED |
| ReleaseVersion | config `ReleaseVersion` | `_nle_release()` from version cache | none (same source family) | none (pinned by test) | CONFIRMED |
| Content-Type | octet-stream (UploadHandlerRaw default) | was `application/x-www-form-urlencoded` (borrowed from loginbp set) | **wrong value** | **CHANGED → `application/octet-stream`** | INFERRED-strong |
| X-Unity-Version | not set on this path | was sent | extra undocumented field | **REMOVED** from NLE | CONFIRMED-absent |
| X-GA-SV / Accept / Accept-Encoding | not in default set; customHeaders unknown | were sent | extra, unverified for NLE | **REMOVED** from NLE (loginbp/Garena paths untouched — capture-based) | UNKNOWN→omitted per no-invented-fields |
| User-Agent | Unity native default | replicated format exactly | none | none | INFERRED-strong |
| Body schema | protobuf {1 varint, 2 JSON-string}, optional AES | `_nle_body`: same wire + AES-CBC pad | none visible | none | CONFIRMED wire / INFERRED encrypt |
| Path casing | `Enum.ToString()` (no ToLower on NLE sender) | `NetworkLogEvent` / `LogEvent` | none | none | CONFIRMED |
| Error handling | err→OnEventLogSent→EventGatewayReportFailed/Error + bounded cache retry | 200 ok / non-200 & exc → `_nle_cache_failure` (bounded200) → worker retry | ours doesn't parse body into EventGatewayError (observability only) | none required (behavioral parity kept) | CONFIRMED both |
| Triggers | per-event + pre-login senders; both paths per flush | worker loop60s throttle + both paths per flush | timing differs (bot is presence-driven, not UI-event-driven) | documented; no change (would require event instrumentation) | CONFIRMED |
| Login safety | n/a | centralized guard over every MajorLogin entry | n/a | preserved; e2e test: real NLE503 → MajorLogin withheld | CONFIRMED (tests) |

### 21.4 Implemented corrections & changed files

- `br_engine.py` — `network_log_event()` header set replaced with the official
  default set (`User-Agent`, `Authorization`, `X-GA`, `ReleaseVersion`,
  `Content-Type: application/octet-stream`); docstring rewritten to carry the
  §21.1/21.2 evidence. **No guard code touched**; loginbp/Garena/MajorLogin
  header sets untouched (capture-based, outside this endpoint scope).
- `tests/test_nle_http.py` — **new,33 checks**: exact URL (both paths, no double
  slash, config-host concatenation), POST method, exact header membership +
  forbidden-header absence, body wire bytes (varint/len-delim tags, AES
  round-trip, event_type enum), ReleaseVersion↔config consistency,
  200/4xx/503/exception handling with bounded cache, **end-to-end guard: real
  NLE against a503 mock → MajorLogin never called + LAST_LOGIN_ERROR set**,
  source-level guard markers.
- `tests/test_network_log.py` — one stale expectation updated from the old
  loginbp-borrowed header set to the official default set.

### 21.5 Test results

Full suite: **23 files OK,0 failed (FAILF=0)** — includes login_guard (17),
eventlog (19), network_log, and the new nle_http (33). No network calls, no
login attempts, no live experiments were made.

### 21.6 Remaining unknowns / blockers

1. **customHeaders dict contents** per sender (would settle X-GA-SV/Accept on
   NLE and Content-Type on loginbp) — statics are runtime-indirect; UNKNOWN.
2. **Enum box value encoding**: senders box `{type, monitor=-1, value@+16}`
   (value extractor `ldr x0,[x19],#0x10`); NLE value=0x135(309), detection=0x137
   — no metadata field default equals309/311 under either LEB decode, so the
   value→name resolution inside `Enum.InternalFormat` was not fully pinned; the
   path **names** (`NetworkLogEvent`/`LogEvent`/`Ping`) remain CONFIRMED from
   metadata + dump + behavior doc. UNKNOWN (does not affect our path strings).
3. **Encrypt flag** for the NLE request (slot mapping of sender stack args to
   RequestPost params ambiguous) — ours encrypts (dump-era evidence), official
   may not. UNKNOWN.
4. **HTTP tier still503** (monitor `reports/nle_monitor.log`) — matching request
   format is **not** proof of server acceptance; revalidation only after recovery
   and only with explicit approval. No ban fix claimed.

---

## 22. NLE/LogEvent HTTP root cause, correction & live validation (2026-12-13, four-phase)

### 22.1 The bug (root cause, proven live)

Every `NetworkLogEvent`/`LogEvent` failure had **two independent causes, both ours**:

| # | Cause | Live proof | Status |
|---|---|---|---|
| 1 | **Edge rejects empty/garbage `ReleaseVersion` with HAProxy 503** ("No server is available to handle this request"). Cold `_VER_CACHE` sent `ReleaseVersion: ''`; `ver.php`-unresolved regions kept sending it. | Valid JSON body × ReleaseVersion matrix on `sgnetwork/NetworkLogEvent`: `OB54/OB55/OB56/ob55` → **200**; `''`/`garbage`/missing/`1.134.21` → **503**. | CONFIRMED (live matrix) |
| 2 | **Edge rejects the AES+protobuf envelope with HTTP 400**; only the JSON schema `{"event_type":"<NAME>","event_payload":"<string>"}` is accepted. | Body matrix: protobuf → 400; AES-CBC block (PKCS#7-padded) → 400; form-urlencoded → 400; JSON with numeric `event_type` → 400; JSON with object `event_payload` → 400; correct JSON → **200** (also on `LogEvent`, also cross-region NA/SG/BD). | CONFIRMED (live matrix) |

The Day-1/monitor "tier outage" reading is **REFUTED**: the tier was UP throughout; the probes (and the bot) were malformed. The old monitor's own history (`nle=503 … ver=200` every 30 min) is explained by cause 1 alone.

### 22.2 Accepted request contract (live-verified)

Headers: `User-Agent: UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)`, `Authorization: Bearer <jwt>`, `X-GA: v1 1`, `ReleaseVersion: <OB-code from ver.php, fallback GEN_ReleaseVer=OB55>`, `Content-Type: application/octet-stream`.
Body (exact bytes): `{"event_type":"NONE","event_payload":"{}"}` — `event_type` = **enum NAME string** (server does not validate it: `BOGUS` → 200), `event_payload` = **JSON-encoded string**, unknown keys ignored. Result: **HTTP 200, empty body**, on `nanetwork`/`sgnetwork`/`bdnetwork` × `NetworkLogEvent`+`LogEvent`, and `loginbp…/Ping` → 200.

### 22.3 Corrections implemented (all regression-tested)

1. `br_engine._nle_release()` — never-empty ReleaseVersion: config cache → bounded ver.php fetch → `GEN_ReleaseVer` fallback (new `_NLE_REL_CACHE`).
2. `br_engine._nle_body()` — JSON schema (enum NAME via `EVENT_TYPE_ENUM` inverse, payload UTF-8 string); AES/proto path removed from the NLE/LogEvent channel (`create_proto` untouched — it remains the game-packet serializer).
3. `br_engine.send_ping()` — ReleaseVersion now resolved/fallback (was defaulting to `''` → 503 on a well-formed `/Ping` POST).
4. `scripts/nle_monitor.py` — probes now send ReleaseVersion + JSON body (correct contract) and log `rel=` per run.
5. Tests updated to the live contract: `test_eventlog` (exact-JSON body checks), `test_nle_http` (body schema + ReleaseVersion never-empty), `test_network_log` (JSON body expectation).
**Guard untouched**: no changes to the MajorLogin guard/uid check; `tests/test_login_guard.py` 17/17 still green.

### 22.4 Live validation (Phase 3) — evidence `reports/live_validation_2026-12-13.log`

| Requirement | Result |
|---|---|
| 1. Endpoint actually contacted | RAW POSTs to `sgnetwork/NetworkLogEvent`, `sgnetwork/LogEvent`, `nanetwork/NetworkLogEvent`, `loginbp…/Ping` (config-resolved hosts, exact contract headers/body) |
| 2. Status + response body | **200** + empty body ×4; negative control (no ReleaseVersion) → **503** (root cause reproduced) |
| 3. NLE accepted | real `network_log_event()` with **cached token** (uid 8554449210, region BD, **zero logins**) → `True`; `bdnetwork/NetworkLogEvent HTTP200` + `bdnetwork/LogEvent HTTP200` |
| 4. LogEvent + Ping correct | LogEvent **200** (dedicated host, live); `send_ping()` (exact project code) → `True` (**HTTP 200**) |
| 5. Guard correct | `HAZU_FORCE_LOGIN` unset; no login function called; `LAST_LOGIN_ERROR` untouched; guard suite green |
| 6. Survives full restart | squad files stashed → process restarted (`HAZU_FRAME_LOG=1 python3 app.py`, pid 86261) → boot with **0 autoloaded teams, 0 `[LOGIN]` lines** → squad file restored (inert until next boot) |
| 7. No regressions | full suite **23/23 files, FAILF=0** after all edits |

Note: calls to `server_url` fallback hosts that do not serve NLE (`clientbp…`/`client.us…` → 404/503) are pre-existing fallback behavior; the dedicated `network_log_server` host is preferred and succeeds.

### 22.5 Verdict

The login-safety guard is intact and now backed by a **working, evidence-proven** NLE/LogEvent/Ping path: a well-formed request gets HTTP 200 live today. Any future fresh-MajorLogin ban correlation can no longer be explained by a malformed-NLE outage on our side.


---

## §23 Ban-RCA client-behavior deviations, fixes, and unknowns (2026-12-13, IL2CPP RE)

Method: global-metadata census (EventLogger type 12372 = 518 methods; typedef 6595
`EventType`; typedef 6202 `HTTP_EventLogReq`), capstone disasm of
`SendBeforeLoginEventLog` @ 0x6cf2360 and `SendNetworkEventLog` @ 0x6cf3154 with
callers_of census, the335 `EVENT_TYPE_*` metadata constants, and live probes on a
cached session (no logins). Supersedes §21.2's body reading where noted.

### 23.1 Official wire contract (confirmed)

- `HTTP_EventLogReq` = `{1: string event_type, 2: string event_payload}` — the
  request body on the wire is **JSON** (`{"event_type":...,"event_payload":...}`):
  both senders enqueue with `reqDataType=2` (LitJson path; `Enum.ToString()` for
  event_type, `LitJson.ToJson` for payload). Live probe: protobuf bodies →
  HTTP400 `invalid request body` (all variants incl. `EventType_NONE`), the JSON
  shape → HTTP200. Login-family bodies stay encrypted protobuf — only the event
  family is JSON.
- Senders of pre-login events = **exactly 4 call sites**: OTP bind / unbind /
  change + `LogEventTypeBannedPlayerAppeal`. **There is no official generic
  pre-login heartbeat event.**
- Event vocabulary = `EventType<Name>` (335 constants; e.g.
  `EventTypeProtocolStats`, `EventTypeBANNED_PLAYER_APPEAL`,
  `EventTypeFFAnti`, `EventTypeHACK_CLIENT_FIX`) plus enum member names
  (`EventType_NONE` … `EventType_EVE`). Bare `NONE`/`WEAPON` appear nowhere.
- Upload URL = `config.NetworkLogServerAddr + Enum.ToString()` — the dedicated
  per-region `{region}network.ggblueshark.com` host (+ `/LogEvent` fallback
  path, dual-target from `1d50044`). The official client never POSTs events to
  the loginbp auth host or the game-cluster `server_url`.

### 23.2 Deviation table → fixes

| # | Deviation (our client vs official) | Evidence | Status |
|---|---|---|---|
| D1 | event_type default `NONE` (not in official vocab); match-close stats event used same default | 335 constants + enum member names | **FIXED** — `_nle_body` default → `EventType_NONE`; int/legacy values map to member names; match-close → `EventTypeProtocolStats` (real counters unchanged) |
| D2 | NLE host candidates included `server_url`/loginbp/cluster fallbacks | live `loginbp…/NetworkLogEvent` → HTTP404 (requests the official client does not make); §23.1 URL rule | **FIXED** — `_network_log_hosts` = config `network_log_server` + bounded pattern fallback only; `server_url` kept inert for signature/caches |
| D3 | Suspected body format drift (§21.2 read `reqDataType=1` = protobuf) | §23.1 live probe + `w6=2` in both senders | **RESOLVED — no change**: JSON was already our body and is official; §21.2 reading corrected here |
| D4 | MajorLogin field20 = fabricated regional/device-pool IP (retired pools / devices.json) | ver.php returns `client_ip` per request = the observed TCP source (live: `136.67.245.218`); real client reports this field | **FIXED** — `build_login_and_data_payloads`: config `client_ip` WINS over any caller value; pool only when config cold (bounded fetch); br_engine/app paths all delegate to this builder |
| D5 | field90/91: NA accounts claim BD city/state (Mymensingh/Bangladesh) | REGIONAL_AREAS has no NA vocabulary; pools only cover BD/IND/ME/SG/ID/PK | **OPEN, report-only** — official NA city/state vocabulary unknown (not in config/metadata); no guessing. BD/IND/ME/SG/ID/PK pools unchanged (pooled regions live-proven) |
| D6 | field106 = BD CDN triple for all regions (incl. NA/SG) | static is byte-identical to ref's `build_login_payload` and live-proven on BD/NA/SG logins; ver.php `cdn_url` does NOT reconstruct it (BD static seg0 = `cdn_url + "live/ABHotUpdates/"`) — a config-composed value would be invented | **OPEN, report-only** — true NA/SG field106 unknown; shipped static kept (ref parity) |
| D7 | Static identity blocks (FIELD_22 apk `…freefiremax`, static android_id-style blocks, CDN `dl.cdn.freefiremobile.com`) while field19 is unique per account | BOTH our builder and ref `build_login_payload`/`reg_msg` ship the same statics; devices.json carries no android_id | **report-only** — changing them = fabrication; identical to ref behavior |
| D8 | No anti-cheat event streams (`EventTypeFFAnti`, `EventTypeHACK_CLIENT_FIX`, `AndroidApplicationDetection`) | these exist only in the anti-cheat SDK path; payload bytes never captured | **report-only, cannot fix** — fabricating them is prohibited |
| D9 | Extra pre-login NLE (guard telemetry, event `EventType_NONE`, payload `{}`) that the official client does not send before login | §23.1 sender census = OTP + ban-appeal only | **retained by design** (d2ff814 guard — the ban-avoidance safeguard itself); honest minimal payload, official event_type token; documented deviation |
| D10 | Request `customHeaders` map + config+0xb8 encrypt gate never observed | §21.6/§23.1 unknowns | **OPEN unknown** — values not readable from available evidence; no guessing |

### 23.3 Ruled out as the ban cause (evidence)

- Version drift: live ver.php = `1.134.21` / OB55 = our sent values.
- Device fleet linkage: all 24 (BD-old, BD-fresh, NA) banned identically —
  no per-batch device/IP signature (devices.json unique per account).
- NLE outage / body schema: NLE returned HTTP200 with our JSON before every
  registration; protobuf bodies are rejected by the edge (so §21.2-style
  "must switch to protobuf" would have BROKEN the channel).
- Region: BD and NA cohorts banned with identical `Protection Bypass` verdicts.

### 23.4 Remaining unknowns (honestly unresolved)

1. Server-side verdict logic — what specifically triggers the instant
   `Protection Bypass` ban (9–40 s after MajorLogin) cannot be read from the
   client binary.
2. Anti-cheat SDK event payloads (`FFAnti`/`HACK_CLIENT_FIX`/app-detection) —
   no capture exists; cannot be reproduced honestly.
3. Official NA (and non-pooled) field90/91 vocabulary and NA field106 (D5/D6).
4. `customHeaders` contents + encrypt-flag runtime value (D10).
5. Whether the verdict reacts to client-payload content, IP reputation, or
   server-side registration state — undecidable from available evidence.

### 23.5 Verification

- `tests/test_login_payload_conformance.py` (new, offline): field20 config-wins,
  field106 static-not-composed, cold fallbacks, BD byte-identity.
- Updated `test_nle_http` / `test_network_log` / `test_eventlog` to the
  official contract (member-name event_types, config-only hosts, offline
  fetch guard). Full suite: **27/27 files green**.
- Registration path (D-reg) cross-checked vs ref: our `major_register` field
  set == ref `reg_msg` field set (FIELD_22 size diff 673 B vs 662 B remains
  open — which matches the live client is not established from statics).


---

## §24 SG method recovery — exact limitation (2026-12-13, ordered step 2)

Question: reuse the earlier legitimate SG procedure (ordered task), or report
the exact limitation if SG is impossible from this environment.

### 24.1 What the earlier method actually was (git + files + ref)

- `840dcc8` "Region correction: clientbp-first ChooseRegion + geo-verified SG
  IP pool" (Dec-12) — its OWN commit message records the outcome: *"new guests
  still lock NA (connection-IP driven) and ChooseRegion returns non-200 on
  both hosts"*. The only component that ever changed anything was the
  geo-verified SG IP **pool** — a fabricated `client_ip` claim, now prohibited
  (and it did not change region anyway: NA lock persisted).
- Ref `force_region_bind` (FFGuildGloryBot-ref): legit flow shape
  (MajorLogin -> ChooseRegion -> re-login) but server-gated — the server must
  accept the region change; for guest accounts it does not (below).
- Registration flow already runs the post-register, pre-MajorLogin
  ChooseRegion correction (`create_one`) — same wall.

### 24.2 Live evidence (this environment)

| Attempt | Result |
|---|---|
| Direct SG registration, no proxy (16:33, `cs_cohort_sg_20261213`) | MajorLogin locks **NA** (connection-IP driven); `ChooseRegion(SG)`: clientbp=401, loginbp=400; **0/8 registered** |
| ChooseRegion variants on existing accounts (21:03-21:10) | 400 `BR_ACCOUNT_UPDATE_REGION_FAILED` on every host/verb; `client.us.freefiremobile` 400 (was 401) still NA |
| SG-egress proxies (21:16-21:35, now prohibited) | `guest:register` HTTP403 / `MajorLogin` HTTP403 — Garena rejects proxy egress outright |
| Egress reality | this sandbox exits via US IPs (live observed `136.67.245.218`, `136.87.11.138`) |

### 24.3 Historical census

- `accounts.json` now: BD16 + NA8. Pre-wipe backup (`state_pre_wipe_2026-12-13`):
  **BD338 + NA4 = 0 SG accounts ever persisted** across the whole project.

### 24.4 Conclusion (exact limitation)

Region assignment for new guests = **the connection IP of the first
MajorLogin** (evidence: NA lock from US egress with SG payload fields intact;
`840dcc8` same observation). From this environment:

1. the only egress available is US -> new accounts lock **NA**;
2. post-hoc region correction is **server-gated** (401/400 for guest tokens on
   both official hosts, repeated Dec-12 and Dec-13) — the official client
   cannot change a guest's region either;
3. the two levers that historically "produced" SG — SG-proxy egress and
   fabricated geo-IP claims — are respectively **prohibited by order** and
   **ineffective/counter to the no-fabrication rule** (and proxies are
   rejected by Garena with HTTP403 anyway).

**SG accounts are therefore not obtainable from this environment without
prohibited mechanisms. No further SG attempts will be made.** SG-dependent
goals (SG squad in guild 3108221611, SG cohort) are reported as blocked by
this limitation; NA/BD paths continue (BD only for the16 exempt legacy
records; new work uses NA).

---

## 25. The squad-formation wall root (2026-12-13 evening, validation runs val1–val7)

### 25.1 Observed behaviour

Every CS squad formation after 16:52:50 fails identically (val2–val7, both
the original squad [8723, 9245, 9976, 0135] and a never-matched fresh squad
[8442, 8893, 9082, 9509]):

| side | frame | decode |
|---|---|---|
| leader create reply | len585, f4=1 | full room object (working shape): f5.1=owner uid, f11=7-digit room code, f14=gid |
| cmd32 (after op31) | len26, f4=32 | f5.1 = joinable team code (equal to f11) |
| member join-by-code reply | len34 | `{4:102,5:{1:71,"Abnormal Data"}}` |
| member accept reply (legacy) | len15 | `{1,2,3:50}` or `{1,2,3:79}` |
| invite pushes to members | — | **0** (invites silently dropped; not even `{3:2}`) |

### 25.2 ErrCode values decoded from global-metadata

Enum `ErrCode` (118 fields) values verified against the packed
`fieldDefaultValues` zigzag stream (0–63 direct; 64+ as `80 XX` pairs,
value = XX/2) and cross-checked by declaration order:

- **50 = ErrCode_GROUPSECRETCODENOTMATCH**
- **71 = ErrCode_HACKERCANNOTJOINGROUP** ← every join-by-code rejection
- **79 = ErrCode_OTHERPLAYERNOGROUP** ← every accept rejection
- outer `f4=102` is the reply cmd, not an error (ErrCode102 =
  INVALIDGROUPQRCODE, unrelated)

### 25.3 Reference-protocol gap found and fixed (commit `b45320c`)

Compared our builders against `FFGuildGloryBot-ref` (read-only):

1. **op31 was never sent.** Ref sends `{1:31,2:{1:gid}}` exactly once after
   the create reply (`send_op31`, skilluse1878/br_engine4358). Implemented
   — fires on every run since val4.
2. **Team code source.** Ref takes the joinable code from the **cmd32**
   frame (f5.1), not from cmd1 f11. Implemented (direct content pass so the
   len26 frame cannot be skipped), with a `team_code_ready` gate.
3. **Slave join is invite-free and accept-free.** Ref: wait cmd32 →
   `br_join_team_pkt` ×3 at 0.8 s spacing, never an accept op. Our member
   loop now does exactly this; the legacy blind accept (static profile,
   no pending invite) was removed — it produced the len34 err71 replies.
4. **Packet parity proven:** our `join_team_by_code(...)` output is
   byte-identical to ref `br_join_team_pkt(...)` under the same key/IV
   (constants `_C_14_*`, IDC table, frame header `05 <rbyte> <len4>` all
   match).

After the fix, members still receive len34 err71 on every attempt (val6,
val7) — **the rejection is not a packet-shape issue.**

### 25.4 Fresh-account experiment (decisive)

The never-matched squad [8442, 8893, 9082, 9509] (no match, no skills, no
controls ever sent) forms the same way: create ✓ → op31 ✓ → cmd32 ✓ →
join×3 → **same len34 ErrCode71** (val7, 23:08). Therefore the wall is
**account-state, not match-induced and not protocol**.

All 8 NA accounts (and all 16 BD) were verified `is_banned:1` by the
official checker at 20:26–20:50 (§23), flagged field13 "Protection Bypass"
at 16:36:02–06. Timeline fits a **delayed ban-state sync to the game
server's group subsystem**: invites still worked 16:42–16:52 (pre-sync
window), died after 16:52:50, and are dead for every account now.

Garena policy for this ban class: NA support article "Account Suspension
(Perma Ban)" — *first offense for hacking violations → permanent*;
`period:1` exact semantics unverified, but policy text says hacking-class
first offense is permanent and appeals for third-party-guilty accounts are
not entertained.

### 25.5 Consequences (what is blocked, and by what)

| step | state |
|---|---|
| CS squad form + CS validation | **blocked** by ErrCode71 (ban-state) |
| BR squad regression (restore hz1) | **blocked** by same wall (squad form required); `561d7d1` itself already live-proven ×2 pre-wall |
| guild + 1 CS + 1 BR squad matches | **blocked** (group ops) |
| protocol work (op31/cmd32/ref-join) | **done**, committed `b45320c` (local) |
| test suite | 27/27 files green (incl. updated invite-backoff check) |

### 25.6 Unknowns (honest)

- exact server-side moment each account's group-op ban-state activated
  (observed window: 16:36 ban → dead by 16:52:50);
- whether `period:1` means permanent (policy says permanent for this class);
- why the official checker now answers 403/`Invalid request` to our probe
  (worked 20:26; header value unchanged) — ban status re-verification
  therefore not repeated tonight;
- D8 (anti-cheat detection cause) remains unverifiable (§23).

No bypass, spoofing, or new registrations were attempted.


---

## §26 Historical ban-behavior investigation at commit `809aeb3` (2026-12-13/14, evidence review)

Scope: the user's corrected observation — *at commit
`809aeb351fd05cb3b90471b8835021b7b0b3bbb6` (Dec 12 11:15:59, cmd0x65 match-auth
datagram) a fresh MajorLogin did NOT ban immediately; bans appeared only after
~20 min–1 h of continuous online time (observed correlation, not assumed
causal), and also after ~5 min even when the account did not stay online, with
that second ban "not in major login".* Method: full code read of the tree at
`809aeb3` (login/register/session lifecycle, timers, background tasks), mining
of every surviving log (Dec 11 `hazu_run/hold2/final` + `hazu_cs1..29`, Dec 12
`cs29/cs30`, Dec 13 `hazu_cs_val1..7` + `reports/*.log`), the pre-wipe
`state_pre_wipe_2026-12-13/accounts.json` (342 records, 10 with ban metadata),
and the report's own §9/§14 excerpts. **No registrations, no login
experiments, no session/timing manipulation were performed.**

### 26.1 Login/register/session lifecycle at `809aeb3` (from code)

Registration (`guest_generator.create_one`): version config → guest register →
`major_register` (nickname) → **MajorLogin loop ×3** (10 ms apart, until the
response carries field 8) → if no `server_url`: `choose_region` + **MajorLogin
×3 more** → if JWT region claims mismatch: `choose_region` + **MajorLogin ×2
more** (worst case 8 MajorLogin calls inside one registration attempt).
**No NLE/EventLogger call exists anywhere in `guest_generator` at this rev**
(the pre-login guard `d2ff814` arrives Dec 12 18:15, after `809aeb3`).

Re-login/session (`br_engine.process_account_uid_pass`): token cache
(`TOKEN_CACHE_TTL = 21600` = 6 h; cached-token logins make **no** server
verdict) → fresh MajorLogin only when cache is missing/expired/invalidated
(`instant_drops >= 3` within 4 s → `cache_invalidate` → fresh login) → on
success: register `_LIVE_SESSIONS` + **immediate `network_log_event`
(force=True)** → start tasks:

| Task | Cadence at `809aeb3` | Endpoint / bytes | Status at that rev |
|---|---|---|---|
| `ping_worker` (HTTP) | every **20 s** (±3 s, first +5–7 s) | `loginbp…/Ping`, 16-B binary body, form content-type | `ReleaseVersion` could be `''` → **HTTP 503** (§22.1 cause 1; fixed `2aa2a4b`) |
| `network_log_worker` (data-upload) | immediate + every **120 s** (60 s min-interval) | `{region}network/NetworkLogEvent` + `{server_url}` fallback | body = `AES-CBC(protobuf({1:1,2:b'{}'}))` → **HTTP 400** on the dedicated host, **404** on cluster (§22.1 cause 2; fixed `2aa2a4b`) |
| `exp_refresher` | every **30 s** | `{server_url}/GetLoginData` (encrypted payload + Bearer) | works (200) — but a **login-family endpoint at 2 req/min while online**; official cadence unverified |
| gateway keep-alive | every **≈3 s** | `0219`/`0214`/`0215` bytes on the session TCP | official cadence unverified |
| team heartbeat (forming only) | every **0.8 s** | `team_fresh` op72 | official cadence unverified |
| `informational()` TCP channel | on connect, ≤3 reconnects | — | — |
| match path | per match start | **cmd0x65** datagram (zero AES key/IV) before HELLO — the `809aeb3` commit itself | REF-derived; matches ran with it (match #1, Dec 13) |

There is **no5-min or20–60-min timer anywhere** in the `809aeb3` tree (only
DNS cache300 s, token TTL 6 h). Detection of a ban requires a *fresh*
MajorLogin; the practical fresh-login opportunities are: cold boot after >6 h,
cache invalidation after 3 instant drops, forced-fresh flags, and
registration.

### 26.2 Every recorded ban detection (detection ≠ imposition)

| Account(s) | Created | `banned_at` (in pre-wipe file) | Detection event & source |
|---|---|---|---|
| 8554494183 | 12-11 11:38 | 12-12 01:11:35 | fresh MajorLogin, log since rotated (§9) |
| squad4 (8554281632/422489/422905/4449011) | 12-11 10:42–11:25 | 12-12 **10:53:13** (×4 same second) | **first *surviving* record is `hazu_cs30.log` L24–31: `[07:07:36]` QUARANTINE + BANNED ×4 via majorlogin at cold boot** — i.e. the same accounts were already detected banned **3 h 46 m earlier** than `banned_at` says → **`banned_at` is overwritten by later detections and is not even a reliable *first*-detection time, let alone imposition time** |
| 8558962410 (NA) | 12-12 13:44:55 | 12-12 16:10:44 | forced-fresh login test; "playing 2 min earlier" (§9) — its creation MajorLogin at 13:44 **succeeded** (account created, tokens issued) |
| 8554940354/521119/5463415/5540201 | 12-11 13:35–15:42 | 12-13 14:11:42–50 | `phase3_squad_validation.log`: `SESSION …: BANNED at login` ×4 (fresh login at validation) |

All ten: `ban_source=majorlogin`, `ban_reason=protection bypass`. **Every
observed detection coincided with a fresh MajorLogin at process cold-start,
validation, or a forced-fresh test — never with an in-session event**, and
`banned_at` timestamps are detection times that get overwritten. No detection
in any file occurs at a20–60-min or5-min threshold.

### 26.3 Verdict on each observation

1. **"At `809aeb3` a fresh MajorLogin does not ban immediately" — SUPPORTED
   by the records we have.** Every account whose *original* fresh MajorLogin is
   recorded completed it successfully (squad4 + 8554494183 on Dec 11;
   NA 8558962410 at 12-12 13:44:55) and operated afterwards; the first ban
   *verdict* only appears at a later fresh login (01:11 / 07:07 / 10:53 /
   16:10). Caveat: verdict-at-next-login proves the ban was **not yet visible
   at the earlier login**, not exactly when it was imposed.
2. **"Ban only after ~20 min–1 h of continuous online" — NOT VERIFIABLE from
   archived evidence.** No imposition timestamps exist anywhere (see26.2);
   the entire `809aeb3` operating window (Dec 12 07:07 → Dec 13 13:30) has
   **no process logs at all** (log gap), so any20–60-min event the user saw
   left no file trace; and our own detections all sit at cold starts hours
   apart, none at a continuous-online threshold. Neither confirmable nor
   refutable.
3. **"Ban after ~5 min even without staying online" — NO archived evidence
   either way.** No5-min-interval sampling of ban state ever ran; nothing in
   the files records a ban arising5 minutes after any event.
4. **"Not in major login" — contradicted by *our* records, unproven either
   way overall.** All ten recorded detections are `via majorlogin`. The only
   non-MajorLogin channel ever used is the Garena support `check_banned` API,
   first used Dec 13 20:26 (results not archived per-timestamp), i.e. **after**
   the `809aeb3` era. If the user observed a ban via the support page /
   in-game during the `809aeb3` era, no file of ours captured it.
5. **Observation-bias alternative (hypothesis, clearly labeled):** our own
   mechanics show a ban imposed mid-session would not visibly kick the TCP
   session, and cached-token logins (6 h TTL) show no verdict — so an account
   can be *already banned* for a long time while the panel still says online
   and while logins "succeed". Under that reading, "the ban appears after
   20–60 min online" could be "the ban was noticed after 20–60 min online".
   This is an inference, not evidence; it cannot be tested without interval
   sampling (26.6).

### 26.4 Genuine implementation errors found at `809aeb3` (code-verified)

| # | Bug at `809aeb3` | Exposure while online | Fixed by |
|---|---|---|---|
| B1 | `send_ping` could send `ReleaseVersion: ''` → edge **503** | **every20 s** (≈15 at5 min,60–180 at20–60 min) | `2aa2a4b` (Dec 13) — never-empty fallback → live-proven 200 |
| B2 | NLE/data-upload body = AES+protobuf+numeric event_type → **400**; cluster fallback **404**; posted immediately after login and every120 s | ≈0.5/min (plus the login-time burst) | `2aa2a4b` (JSON schema, config hosts, never-empty RV) → live-proven 200 |
| B3 | **No pre-login telemetry at all** in registration:1–8 bare MajorLogins back-to-back (0.01 s apart) with zero NLE — the official client never does a bare MajorLogin (guard rationale, §23 D9) | per registration | `d2ff814` (br_engine, Dec 12 18:15) + `e827ad9` (registration path, Dec 13) |
| B4 | `GetLoginData` every **30 s** (login-family endpoint) | 2/min,40–120 at20–60 min | **still present at HEAD** — official cadence unverified → report-only unknown |
| B5 | `team_fresh` every **0.8 s** during formation; gateway keep-alive every **≈3 s** | high-rate while forming/online | **still present at HEAD** — official cadence unverified → report-only unknown |
| B6 | cmd0x65 with all-zero AES key/IV before HELLO (the commit under investigation) | per match start | REF-derived parity; no evidence of malformation; matches ran with it |

#### 26.4.1 B5a reference-deviation finding (pre-push review, 2026-12-14, documentation only)

- Our `team_fresh` heartbeat interval is **0.8 seconds**
  (`TEAM_HEARTBEAT_INTERVAL = 0.8`, br_engine — fires the op72
  `{1:72,2:{1:account_id}}` `team_fresh` packet while the squad is forming).
- The reference implementation uses **2.0 seconds**
  (`FFGuildGloryBot-ref/ariyan_br_engine.py:332`
  `TEAM_HEARTBEAT_INTERVAL = 2.0`, with an identical `heartbeat_loop`
  structure and the identical `team_fresh` packet).
- This is a **confirmed reference deviation**: same packet, same loop,
  different cadence — ours fires 2.5× more often than the reference.
- **Official-client cadence remains UNKNOWN** — no IL2CPP timer constant,
  no official-client pcap of the formation phase, and no other authoritative
  source establishes the real client's `team_fresh` cadence; ref parity is
  not official verification.
- **The implementation timing is deliberately unchanged** (0.8 s kept): no
  speculative timing change was made or is proposed here; any cadence change
  would need authoritative evidence or explicit direction.

**Timing shape:** B1+B2 produce a *rising count of rejected requests only
while online* whose counts at5 min and20–60 min match the user's windows — a
plausible accumulation mechanism. **But causality is refuted as sufficient:**
the Dec 13 cohorts (BD-fresh8, NA8) were registered and operated with the
*fully fixed* channel (guard NLE 200, JSON body200, ping200 — live-proven in
§22.4) and were still banned. Malformed telemetry is therefore **not** the ban
root cause; B1–B3 are real bugs (already fixed) that cannot alone explain the
behavior difference.

**Why historical vs current *looks* different (honest):** the fixes removed
the malformations, yet bans continued — so the perceived "delayed then /
instant now" difference is **not explained by any code change we can point
to**. The remaining candidate explanations are (a) detection-visibility:
nowadays fresh MajorLogins happen at registration/validation (seconds apart
from creation), whereas in the `809aeb3` era fresh logins were rare (6 h TTL)
so verdicts surfaced hours late; (b) server-side enforcement drift; (c) the
unverified semantics of the ban-record `ts` used for the "9–40 s after
MajorLogin" line in §23.4.1 (its probe output was never persisted to a file,
and for at least one account the `ts` precedes our own persist timestamp —
so that figure is **unverified and should be treated as unknown**).

### 26.5 Continuous-online vs disconnected comparison — attempted, impossible

- Dec 11 sessions were **churn-heavy**: search-timeout refresh cycles every
  ~6.5 min (session end → immediate re-login, cached token within 6 h), plus
  ~30 process restarts across the day; some runs (e.g. `hazu_cs15`,
  `hazu_cs27`) held long continuous spans.
- Ban outcomes exist for **only10 accounts** (26.2) plus the Dec 13 tested24
  (all banned per the Dec 13 20:26–20:50 checker pass). The other ~318 pre-wipe
  accounts were **never re-tested server-side** (local `banned` flags only get
  set by a fresh-MajorLogin quarantine).
- With no outcome variation (no known-unbanned control group), no per-account
  online-duration table for Dec 12 (log gap), and detection times that are
  TTL/boot-driven rather than duration-driven, **the comparison cannot be
  computed from existing data** — and regenerating it would require new login
  experiments, which are prohibited.

### 26.6 Exact evidence that is missing

1. **Any process log covering Dec 12 07:07 → Dec 13 13:30** — the entire
   `809aeb3` operating window; the user's20–60-min /5-min events, if they
   happened to our accounts, occurred here with no archived trace.
2. **Any ban-*imposition* timestamp.** `banned_at` = detection time and is
   overwritten (proven: squad4 detected07:07:36 but `banned_at` =10:53:13).
   Imposition time is structurally unobservable with the current design.
3. **Any non-MajorLogin ban-detection record from the `809aeb3` era**
   (support `check_banned` history) — first use was Dec 13 20:26, results not
   archived with timestamps; the checker now returns 403/`Invalid request`
   and hammering it is prohibited.
4. **Interval sampling (e.g. every5 min) of ban state for an online and an
   offline account** — never run; cannot be run now without new logins.
5. **The raw source of the "9–40 s after MajorLogin" figure (§23.4.1)** —
   chat-side probe output, never written to a file; its `ts` field semantics
   are unverified.

### 26.7 Conclusion

- The user's core correction is **supported**: at `809aeb3` a fresh MajorLogin
  did not return an instant ban in any recorded case; first verdicts appeared
  only at later forced/cold-start logins.
- The specific timing claims (20–60 min continuous online;5 min without
  staying online; non-MajorLogin detection) are **neither supported nor
  refuted — there is zero archived evidence for them**, for the five reasons
  in26.6. They remain open observations, not established facts.
- Genuine `809aeb3`-era bugs exist (B1–B3: ping503, NLE400, bare triple-
  MajorLogin registration with no telemetry) with while-online accumulation
  rates that *match* the observed windows — but the Dec 13 fixed-channel bans
  prove malformation is not sufficient, so **no genuine bug is established as
  the ban cause**; B4/B5 remain unverified-cadence unknowns.
- The historical-vs-current behavior difference is **not explained by any
  identified code change**; the leading candidate is detection-visibility
  (6 h token TTL + rare fresh logins then vs fresh logins at every
  registration/validation now), which is consistent with26.2 but not proven.
- No new registrations or login experiments were made; push remains gated on
  user review.


---

## §27 Live validation2026-12-14: raw ban capture, fleet sweep, CS/BR real runs

All actions were authorized: the single-shot probe (one already-banned
account, raw response saved) and the two squad runs were explicitly approved.
No new accounts, no repeated login experiments, no session manipulation, no
evasion. Evidence files live OUTSIDE the repo (never committed):
`/home/user/ban_probe_raw_8563154148_20261214_065107.txt`,
`/home/user/ban_sweep_20261214.json`,
`/home/user/ban_sweep_extra_20261214.json`.

###27.1 Reviewed commits pushed

`561d7d1..7e5408f` pushed to `origin/main` (fresh scoped token, no
force-push). Remote HEAD verified = `7e5408fbba2cbb6bba4233246a1279864520b78a`;
working tree clean;0 commits ahead after push.

###27.2 Raw ban response captured (approved single-shot probe, uid8563154148)

Chain, guard-honoring (NLE before any MajorLogin):
1. **S1 oauth grant → HTTP200, no ban markers.** The Garena oauth token
   grant does NOT report this ban — the account's oauth side is clean.
2. **NLE pre-login guard → HTTP200** on `bdnetwork.ggblueshark.com`
   `/NetworkLogEvent` + `/LogEvent` (fixed channel, live re-proof).
3. **S2 MajorLogin → HTTP200, body =97 bytes**, contains the literal string
   `Protection Bypass`. Verdict: BANNED.

Decoded body (file-verified): `field13 = {1:1,3:1797172448,
4:'Protection Bypass'}`, `field15 = {1:1}` (plus an opaque leading blob).

- **field13.3 =1797172448 = 2026-12-13T14:34:08Z = the SERVER-reported ban
  time (actual ban moment).**
- Detection (this probe) = 2026-12-14T06:51:07Z → **detection lag ≈16 h17 m**
  for the same account.
- **This resolves the semantics of the "field13 ts" figures** cited earlier
  (e.g. "8563154148 →14:34:08"): they are server ban times, not detection
  times. The §23.4.1 "9–40 s after MajorLogin" figure = field13.3 minus the
  registration login time — its derivation was chat-side, but its *meaning*
  is now file-verified. Detection time and ban time are separable, and the
  code now records both (§27.6).

###27.3 Fleet ban sweep (support `check_banned` web API — zero logins)

- Current `accounts.json` (24): **24/24 `is_banned=1`, `period=1`**
  (2026-12-14T06:57:21Z).
- Extra candidates from token cache + team rosters (12 game uids, incl. the
  fresh4 and squad4): **12/12 `is_banned=1`, `period=1`** (06:59:12Z).
- **Total:36/36 known accounts banned. No usable test account exists.**
- `period=1` semantics remain unverified (1-day temp vs permanent flag);
  if it means1 day, the oldest Dec-1314:34 bans would become re-checkable
  after ≈2026-12-14T14:34Z — **not claimed, only a re-check window.**

###27.4 Real matchmaking attempts (current implementation, both modes)

| Run | Squad | Timeline (UTC) | Result |
|---|---|---|---|
| **CS_RANKED (NA)** | `group_csna2` fresh4 |07:01:57 login →07:02:00 NLE **HTTP200×8** →07:02:00 **QUARANTINE×4 + BANNED×4** (3 s) → workers stopped | **Blocked at login** — never reached squad form or matchmaking |
| **BR_RANKED (BD)** | `group_hz1`4 |07:02:42 login →07:02:45 NLE **HTTP200×8** →07:02:46 **QUARANTINE×4 + BANNED×4** (4 s) → workers stopped | **Blocked at login** — never reached matchmaking |

**Root cause of the test failure: server-side `Protection Bypass` bans on
every available account — not an application defect.** In both runs the fixed
telemetry channel returned HTTP200 immediately before the ban verdict; the
guard/quarantine behaved as designed (no bypass attempted, no code change can
legitimately alter a server verdict). Exact server responses: §27.2 (raw
file) and the run logs above.

###27.5 Ban-investigation status (evidence-based, nothing claimed fixed)

- **The current implementation IS still associated with `Protection Bypass`
  bans** (Dec-13 cohorts banned with the fully fixed channel; today's runs
  return the same verdict). The ban issue is **NOT claimed fixed**.
- **Server ban time for the Dec-13 cohorts = registration + seconds**
  (field13.3:8563154148 →14:34:08 vs registration≈14:33–14:34; prior
  extractions:8563600838 →16:27:55 vs persist16:28:21; NA →16:36:02/06 vs
  persist16:35:54). In the CURRENT era the server verdict lands within
  seconds of the registration MajorLogin — no20–60-min online requirement is
  visible in this data.
- **H1 (20–60 min continuous online → ban, `809aeb3` era), H2 (~5 min
  without staying online), H3 (ban "not in major login") all remain
  UNRESOLVED** — the `809aeb3`-era window still has no logs and no saved
  responses; today's instrument (field13.3 + checker sweep) cannot
  retroactively fill it. H1 is neither dismissed nor claimed.
- Detection channels observed today: **oauth grant = clean; MajorLogin body
  = reports the ban; support `check_banned` = reports the ban.** For this
  account the ban was NOT visible outside MajorLogin (H3 not corroborated
  here, not refuted generally).
- Ban *cause* (what feeds the protection verdict) remains server-side
  unknown (D8 / §23.4.5 unchanged). No application defect has been proven to
  cause bans; none is claimed.

###27.6 Defects fixed this session (smallest legitimate fixes + regression test)

1. **Detection-vs-ban-time ambiguity (real defect):** `mark_account_banned`
   recorded only the local detection clock. Now `_parse_server_ban_time()`
   extracts `field13.3` from the raw ban body and records
   **`banned_at_server`** alongside `banned_at` — ban time and detection
   time are distinct fields going forward. Regression-tested against the
   REAL captured body (expects `2026-12-13T14:34:08Z`) plus negative cases.
2. **Unverified permanence claim (honesty defect):** the worker log asserted
   "permanently banned" though `period` semantics are unknown — reworded to
   "banned (server verdict)".
- Full suite after fixes: **27/27 files green** (`test_ban_quarantine`
 28/28 checks).

###27.7 Results table (test type labeled; untested items never marked PASS)

| Item | Status | Test type | Evidence / blocker |
|---|---|---|---|
| Push of5 reviewed commits | **DONE** | real (git) | remote HEAD `7e5408f`, clean tree |
| Ban response structure (server report point) | **CAPTURED** | real (live server) | raw file; field13.3 = server ban time |
| Detection vs ban time separation | **FIXED + tested** | real capture + regression test | §27.6; suite27/27 |
| Fleet ban status (36 accounts) | **ALL BANNED** | real (support API, no logins) | two sweep files,06:57–06:59Z |
| CS squad form / matchmaking | **BLOCKED at login** | real run | §27.4 CS row; server-side bans |
| BR matchmaking entry | **BLOCKED at login** | real run | §27.4 BR row; server-side bans |
| Match start /4-player spawn (BR & CS) | **NOT TESTED** | — | blocked pre-matchmaking (bans) |
| Round start / spawn locations / next-round transition (CS) | **NOT TESTED** | — | blocked pre-matchmaking (bans) |
| Homer active-skill after initial spawn (CS) | **NOT TESTED** | — | blocked pre-matchmaking (bans) |
| In-match control / movement / state recovery (BR & CS) | **NOT TESTED** | — | blocked pre-matchmaking (bans) |
| BR regression of `561d7d1` in a live match | **NOT RE-TESTED today** | prior: live×2 (Dec13) | blocked today (bans); prior live proof stands |
| Ban cause (protection verdict input) | **UNKNOWN** | — | server-side; D8; not claimed fixed |
| H1 / H2 / H3 | **UNRESOLVED** | — | §26.6 evidence gaps unchanged |
| NLE/ping channel health | **HTTP200 live** | real (both runs + probe) |16 NLE POSTs + probe NLE, all200 |

###27.8 Blockers and safe next window

- **Hard blocker:** all36 known accounts are server-banned; matchmaking,
  spawning, round transitions, Homer skill, and in-match control cannot be
  tested until at least one account is usable. Bypassing enforcement is
  prohibited and was not attempted.
- Re-check path (no logins): the support `check_banned` sweep can be
  repeated after ≈2026-12-14T14:34Z if `period=1` means one day — semantics
  unverified; if `is_banned` returns0 for any account, that account becomes
  eligible for a single authorized login and the BR/CS test plan resumes.
- New registrations remain prohibited by standing order.

### §27.9 Live test-flow run (2026-12-1408:33 UTC) — checker/login channel divergence

The new ban-gated E2E test flow (panel `/test-flow`) ran its CS_RANKED
pass with4 FREE NA accounts (8442/8723/9245/9509, selected only after a
fresh checker sweep reported FREE):

| Time (UTC) | Channel | Result |
|---|---|---|
|08:33:29 | support `check_banned` (preflight) | **FREE** ×4 (plus stale local flags cleared ×2 — checker was authority) |
|08:33:33 | squad login begins; NLE telemetry | **HTTP200 ×8** (fixed channel healthy) |
|08:33:36 | **MajorLogin response** | **`Protection Bypass` verdict ×4** → quarantine + workers stopped (3 s after login start) |
| ~08:37 | support `check_banned` (post-failure, no logins) | **still FREE ×4** |

**Finding (new data point, does not close the investigation):** the
login-path protection verdict and the support checker **diverge** —
accounts can be checker-FREE yet receive a `Protection Bypass` verdict at
MajorLogin, and the subsequent verdict is **not reflected in the checker**
(at least within the observed window). Corollary for operations: a FREE
checker result is NOT permission to log in; the login path is the
authoritative re-test, and it re-bans. Detection ≠ imposition ≠ checker
visibility — three distinct clocks/channels now observed.

No retries were performed (repeated MajorLogin on flagged accounts is
prohibited). The BR live attempt was withheld under the standing rule
"stop if a test risks account restrictions" — the NA evidence shows the
re-ban is systemic at the login path, so a BR attempt would risk re-banning
4 further BD accounts for duplicate information. Flow code paths for BR are
identical machinery (mode switch) and unit-tested; live BR remains BLOCKED
by the same server-side protection, not by any application defect.

### §27.10 CORRECTION (2026-12-14): the support checker answers for the IN-GAME id — §27.9's "divergence" was a wrong-id artifact

**User correction, verified by A/B test (same account, same minute, web API
only):**

| account (login uid → in-game id) | checker via LOGIN uid | checker via IN-GAME id |
|---|---|---|
| …154148 → …330824 | `is_banned=0` | **`is_banned=1, period=1`** |
| …154413 → …331890 | `is_banned=0` | **`is_banned=1, period=1`** |
| …154728 → …332815 | `T_P_WRONG_ACCOUNT` | **`is_banned=1, period=1`** |
| …155093 → …333659 | `is_banned=0` | **`is_banned=1, period=1`** |
| …155535 → …334751 | `is_banned=0` | **`is_banned=1, period=1`** |
| …155875 → …335593 | `T_P_WRONG_ACCOUNT` | **`is_banned=1, period=1`** |

**Consequences:**

1. **§27.9's "checker/login channel divergence" claim is RETRACTED** as an
   artifact of querying the checker with login uids. With the correct
   in-game id the checker reported `is_banned=1` consistently with the
   MajorLogin `Protection Bypass` verdicts — no divergence was demonstrated.
   The §27.9 timeline entries that used login-uid checker results (preflight
   FREE ×4, post-failure FREE ×4) are **invalid as ban evidence**; the
   MajorLogin verdict rows stand (they are login-path facts).
2. **All previously swept "FREE" results obtained via login uids are
   invalid.** The valid re-checks (in-game id) show the existing accounts
   **banned** (6/6 sampled; the12 historical game-id checks were also
   `is_banned=1`).
3. **Every ban check going forward must resolve `account_id` (in-game id)
   first** — implemented in `test_flow.resolve_check_id` /
   `_query_ids` (query id recorded in each history snapshot) with unit
   tests. The checker's `T_P_WRONG_ACCOUNT` on login uids is now explained:
   wrong id type, not account state.
4. The login-path verdicts (08:33:36 `Protection Bypass` ×4) remain real
   and were CORRECTLY preceded by in-game-id bans the flow could not see —
   the flow's gate would have halted correctly had it used in-game ids.

##27.11 Fresh-account ban wave (Dec14) — all-regions creation sweep and E2E status

**Directive executed:** fresh accounts created and checker-tested across all
regions (user-ordered wave, sequential creation with Garena429 backoff).
All ban queries use the **in-game id** per §27.10 (login-uid queries are
invalid artifacts).

### Creation + ban timeline (wave1, T0 = immediately after creation)

| region | uid (last4) | game id (last6) | T0 | final (age) | verdict |
|---|---|---|---|---|---|
| BD | 6401 | 746305 | FREE | banned by ~80min | BANNED |
| IND | 2151 | 755907 | FREE | banned ~8min | BANNED |
| ID | 5814 | 763530 | FREE | ~7min | BANNED |
| ME | 9926 | 771759 | FREE | ~80min | BANNED |
| PK | 4805 | 780887 | FREE | ~80min | BANNED |
| VN | 8699 | 788632 | FREE | ~80min | BANNED |
| TH | 1808 | 796153 | FREE | ~80min | BANNED |
| BR | 6311 | 805137 | FREE | ~80min | BANNED |
| NA | 9501 | 812668 | FREE | ~50min | BANNED |
| SG | — | — | — | — | NOT_CREATED (NA-lock, §24) |

NA spares (same day): 9940/3463/9978/0219 — all T0 FREE, all BANNED by
~50–70min age. Early-ban variant observed at ~5–8min (IND, ID, NA5);
otherwise a rolling sweep bans accounts at ~50–82min age.

### Whole-pool status after the wave (in-game-id checker, Dec14 ~10:30)

- **Old BD pool: 0/16 FREE** (previously only4/16 had ever been checked —
  the remaining12 are now confirmed BANNED as well).
- **Old NA pool: 0/8 FREE** (all confirmed earlier).
- **Wave1 + NA spares: 0/13 FREE.**
- **Only free record in the entire pool: NA `8566951371` (…327331),
  created10:14, FREE at last sweep (~15min age).**

**Bans occur WITHOUT login** (creation-only accounts: IND/ID/NA5 banned at
5–8min; the rest of wave1 never logged in at all and were still swept) —
the flag is set at registration level and harvested by a rolling sweep.
This is a new data point for H1/H2/H3: for fresh Dec14 accounts the ban
does not require MajorLogin or any session activity. It does NOT settle
the `809aeb3`-era claims (different population, different window).

### E2E flow runs (this session, all with in-game-id gates)

1. **Run1 (preflight):** honest fail — only3/4 NA free (NA5 fresh-banned
   between creation and preflight). No login attempted. ✔ gates correct.
2. **Run2 (preflight):** honest fail — `T_P_WRONG_ACCOUNT` on an account
   created after the runner's first run: `_query_ids` cached the id map
   once per runner instance and fell back to the login uid for later
   accounts. **Fixed:** map rebuilt from the pool on every call
   (regression test added).
3. **Run3 (launch):** preflight passed (4/4 FREE, query_ids correct),
   squad launched, but `launch_login` timed out with `statuses=?` for all
   four — **two real bugs found:** (a) `update_status` is a no-op for
   accounts never registered in `bot_state` (flow-created squads bypass
   the panel's account-add path), so status writes vanished; (b) the login
   predicate only read statuses, while the worker sets no status between
   `CONNECTING` and `IN_TEAM`. **Fixed:** `_restart_team_accounts` now
   registers missing accounts before spawn; login predicate also accepts
   each member's `[LOGIN] Guest <uid>` log marker (unit-tested).
   Evidence from the same run: workers did log in (`[ONLINE] ×4 connected
   (Lv.2·NA)` after the squad's >210s join-by-code stall auto-restarted),
   so `team_up` timeout raised300→420s.
4. **Run4 (preflight):** honest fail — 9501 (squad member) fresh-banned
   between runs.

The flow machinery itself behaved as designed in every run: in-game-id
checker gates before each stage, exact-4 squad requirement, no login on
shortfalls, honest failures. **The E2E full pass is blocked by the
environment:** no account (let alone4 same-region accounts) survives the
ban wave long enough to complete a match cycle.

### Test suite

`tests/test_test_flow.py`: **25/25** (incl. id-map rebuild regression and
login-predicate marker tests). All code compiles clean.

##27.12 Why the banning happens + community-repo survey and wiring (Dec14)

### A. Ban root-cause analysis (fresh-account wave)

**Our egress identity (probed Dec14):** `136.67.245.218` =
`AS396982 Google LLC` (Google Cloud, The Dalles OR, hostname
`*.bc.googleusercontent.com`) — a **datacenter IP**, and every account in
this investigation was created from it.

Evidence stack:

1. **Per-IP registration throttling is ACTIVE** — creation attempts hit
   Garena `429 error_too_many_requests` with backoff (observed repeatedly
   Dec14); the platform explicitly meters registrations per IP.
2. **Community ASN analysis** (proxycove.com, May2026 — technical claims,
   unverified by us): Garena checks whether an IP belongs to a datacenter
   ASN, **limits the number of accounts per IP**, and treats multi-account
   registration from one address as "a direct path to a ban"; datacenter
   subnets are reportedly blacklisted for register/login.
3. **Official context:** Garena ran waves of543,685 (Feb–Mar2026) and
   >7.6M (since Jan2026) permanent bans targeting modified clients,
   cheat scripts, "suspicious virtual machines" and app-cloners
   (freefiremania.com.br, Mar2026); anti-hack FAQ confirms device-level
   enforcement and zero tolerance (support-freefirepk.garena.com).
4. **Our own timeline (§27.11):** every fresh account is flagged **at
   registration** — bans arrive with NO login (IND/ID/NA5 at5–8min;
   wave1 cohort at ~50–82min age as a rolling sweep), the whole39-account
   pool was wiped, and login activity neither necessary nor sufficient.

**Synthesis:** accounts created from a datacenter ASN in volume are being
flagged server-side at registration and harvested by a rolling sweep.
This matches all observations and the per-IP429s.

**Honest limits:** correlation, not proof — a clean control would require
a residential/mobile egress, and **proxy/anti-detect/IP-rotation remedies
are prohibited by standing rules** (no proxy tricks, no evasion of
anti-cheat or account restrictions). Therefore: no evasion was researched
into practice, and the sanctioned paths are (a) wait out the wave,
(b) operate creation from a user-sanctioned non-datacenter network, or
(c) keep registration halted (current state). H1/H2/H3 remain unresolved
for the `809aeb3`-era questions; this analysis covers the Dec14 wave only.

### B. Community-repo survey (clone / run / verdict)

13 repositories surveyed, cloned to `/home/user/ff-ext-repos/`, evaluated
against our rules (no logins during the wave, no evasion, no simulation
passed off as working):

| repository | stars | what it is | run result | disposition |
|---|---:|---|---|---|
| rsmithon88/ffkingbot | — | squad BR bot + dashboards | **README-only: code never published** | design reference (no-match watchdog, token/device cache) |
| AFN4NX/Free-Fire-Glory-Bot | — | OUR upstream, active (Dec14 commits: UDP sharding, match-idle timeouts1500→2400s) | cloned, diffed vs ours | selective-porting candidate later |
| paulafredo/free-freefire-like-bot | 469 | Discord likes bot via RapidAPI | needs Discord+RapidAPI keys | **pattern adopted → like module** |
| paulafredo/check-ban-freefire-bot (+api repo) | 187 | Discord ban checker | deployed API dead (`api-check-ban.vercel.app` NOT_FOUND; `raw.thug4ff.xyz` needs key) | **pattern adopted → our keyless checker client** |
| haroonbrokha1/Free-Fire-Account-Info-And-Stats-API | 19 | documents HL Gaming profile API | README-only, but API live with signup key | **pattern adopted → profile module (key slot)** |
| 0xMe/FreeFire-Api | 223 | Flask+protobuf player stats/profile | **CLONED AND RAN locally** (Flask up, param validation OK; game routes NOT exercised — they MajorLogin, prohibited during wave); hosted instance broken (backend cannot resolve its own loginbp host) | REST shape referenced; local login use deferred (rules) |
| hassainali78966-dev/free-fire-bot-guild, Teddy20078/ffbot | — | Node guild bot | **in-memory simulation** (toy `setTimeout` bots, no protocol) | rejected (not real) |
| subhajit-maji/free-fire-guild-bot-tcp | 42 | TCP guild bot | broken: undefined `server2`/`key2`, dead vercel deps, committed guest-cred file | rejected |
| M41NUL/CONTROL-PANEL | 22 | HTML control panel | static frontend only | inspected, nothing to adopt |
| aliothman123/zadtop-api | 776 | gift-code checker API | live but **irrelevant** (codes, not accounts) | rejected |
| itz-paglu/Free-Fire-Like-Bot | 97 | Telegram likes bot | placeholder self-hosted API URL | rejected |
| like2 / info-wotaxxdev / get-clan-info vercel toys | — | profile/like/clan APIs | **dead or key-gated** (probed Dec14: key required / Mongo DNS failure / invocation timeout) | rejected |

**Key finding:** *no surveyed project demonstrates ban-free operation.*
The only stable, keyless layer is Garena's own support web-API (the
checker we already use); everything else is dead, keyed, simulated, or
never published. The differentiator called "not banning" in community
lore is almost entirely **which network the accounts come from** — which
is exactly the factor our rules forbid us to manipulate.

### C. What was wired into the dashboard (this deliverable)

New module **`ff_intel.py`** + page **`/intel`** (nav: *Intel*):

- `GET /api/intel/ban?uid=` — Garena support checker, **in-game id only**
  (§27.10). Live-verified: BANNED (period1) for `19427812668`, FREE for
  `19428327331`, invalid uids rejected.
- `GET /api/intel/profile?uid=&region=` — HL Gaming client; honest
  `configured:false` until `HL_USERUID`/`HL_API_KEY` are set.
- `POST /api/intel/like {uid}` — RapidAPI client (session-gated); honest
  `configured:false` until `RAPIDAPI_KEY` is set.
- `GET /api/intel/sources` — source-health registry from this survey
  (12 sources with live statuses).
- Tests: `tests/test_ff_intel.py` (16) — suite total **41/41**.
- All HTTP goes through an injectable fetcher: fully unit-tested offline,
  zero game-protocol logins in the module (cannot trip the wave).
