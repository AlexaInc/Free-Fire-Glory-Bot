# Free-Fire-Glory-Bot — Full Code Analysis & Workflow Map

> Analysed: 2026-12-11 · 11 commits · `app.py` 3,990 lines · `br_engine.py` 4,625 lines · `guest_generator.py` 1,050 lines · 4 HTML templates (~5,750 lines)
> It **runs**: I started it on port 20000 and all routes responded (`/api/ping`, `/api/stats`, `/api/teams`, `/`).

---

## 1. What this project actually is

Not a "guild helper" in the innocent sense. It is a **Free Fire protocol bot**:

1. It **generates fresh guest accounts** programmatically (no human sign-up).
2. It **logs them in** via Garena's HTTP API (`MajorLogin` → `GetLoginData` → JWT).
3. It **auto-joins them into your clan/guild**.
4. It **forms a 4-man squad** with those fake bots, invites/accepts through the team protocol, and **starts BR matches**.
5. It runs **UDP game-server sessions** with movement + anti-AFK packets so the match completes and the accounts earn **match EXP and guild glory**.
6. It presents all this in a **web panel with user accounts, credits, coupons and an admin panel** — i.e. it is packaged as a *paid-service reseller platform*.

So the codebase = **bot engine + multi-tenant SaaS wrapper**.

---

## 2. File map

| File | Lines | Role |
|---|---|---|
| `app.py` | 3,990 | aiohttp web server: routes, sessions, users/credits/coupons/notices, team-file storage, squad creation orchestration, clan glory scraping, all REST APIs. Imports `br_engine` and shares a single `BotState`. |
| `br_engine.py` | 4,625 | The engine. TCP/UDP protocol, crypto (AES/TEA/CRC7/varint), protobuf builders, login flow, squad coordination, match runner, movement + anti-AFK, keep-alive, reconnect loops. |
| `guest_generator.py` | 1,050 | Guest account factory (`AccountGenerator.generate_batch`) — device fingerprint, register, login, returns uid/password/JWT/session keys/server addrs. |
| `message_ids.py` | 1,884 | `MESSAGE_ID_TO_NAME` — the UDP/RUDP opcode table (100 = JOIN_MATCH, 104 = START_FIRE, …, ~1800 entries). |
| `*_pb2.py` | small | Compiled protobuf schemas: `JXEFF`, `JXETeam`, `thunderFF`, `StartMatch`, `reqClan`, `infoClan` (+ `JXE_X.py`/`JXE_XT.py` alias shims). |
| `templates/login.html` | 610 | Landing + sign-in/register page. |
| `templates/dashboard.html` | 2,706 | User panel: launch squads, glory charts, guild cards, modals, coupons, history. |
| `templates/index.html` | 1,010 | "Live console" (standalone visual page, no API calls). |
| `templates/admin.html` | 1,429 | Admin panel: users, credits, coupons, notices, engine settings, logs, squads. |
| `*.json` | — | Flat-file "database": `users.json`, `teams/group_*.json`, `clan_history.json`, `glory.json`, `coupons.json`, `notices.json`, `devices.json`, `token_cache.json`, `accounts.json`, `clan_state.json`. |

---

## 3. Runtime architecture

```
                 ┌──────────────────────── aiohttp app (app.py) ────────────────────────┐
 Browser ──────► │ /login /dashboard /index /admin-panel  +  ~45 /api/* routes           │
                 │ in-memory: _sessions{}, _clan_info_cache{}                            │
                 │ global:    bot_state = BotState()  ◄── set into br_engine             │
                 └───────────────┬──────────────────────────────────────────────────────┘
                                 │ asyncio.create_task
                 ┌───────────────▼──────────────── br_engine.py ────────────────────────┐
                 │ account_loop_guest(uid,pwd)  ← 1 task per bot, infinite reconnect    │
                 │   process_account_uid_pass → guest login (HTTP) → run_account_worker │
                 │       ├─ ping_worker (HTTP /Ping)                                    │
                 │       ├─ informational() task (TCP "ChaT" line)                      │
                 │       ├─ exp_refresher → refresh_account_profile (stats polling)     │
                 │       └─ functional_battle_royale()  ← the real workhorse            │
                 │             ├─ _team_coordinator()  (leader election, 4 peers)       │
                 │             ├─ create_team / invite / accept / ready_for_game         │
                 │             ├─ start_match_team → RUDP join → match_code             │
                 │             └─ play_game() per match → UDP socket                    │
                 │                    ├─ movement_worker / auto_move_loop (opcode 2001) │
                 │                    ├─ send_anti_afk_fire() (opcode 104)              │
                 │                    └─ keepalive_ping()                               │
                 └──────────────────────────────────────────────────────────────────────┘
```

Everything is **one process, one event loop, no DB, no queue** — state lives in RAM + JSON files written with an atomic-write helper.

### Startup sequence (`main()` in app.py)
1. `BotState()` created; injected into `br_engine` via `set_bot_state()`.
2. aiohttp app + routes built in `create_web_app()`; listener on `0.0.0.0:20000` (`SERVER_PORT`/`PORT` env override).
3. `load_all_team_files()` scans `teams/group_*.json`; for every saved squad it re-registers each bot in `bot_state` and **respawning `account_loop_guest` workers** → squads auto-resume after restart (tokens reused if younger than `TOKEN_CACHE_TTL` = 6 h).
4. `await asyncio.sleep(3600)` forever.

---

## 4. End-to-end workflow (the part that matters)

### A. Account creation ("Launch squad", user-facing)
`POST /api/user/start_guild {clan_id, region, count}` → `api_start_guild`
1. Session check, credit check (`count` credits per launch), appends to `user.guilds`, saves.
2. `asyncio.create_task(create_four_accounts(region, clan_id, count, owner))`.
3. `create_four_accounts` (`app.py:2185`):
   - sets `bot_state.creating` + `create_meta` progress object (this is what the UI polls via `/api/progress`),
   - runs `AccountGenerator.generate_batch(...)` **in a thread executor** (blocking `requests`-style code),
   - writes `teams/group_<clan>.json` with uid/password/account_id/JWT/server_url/functional_addrs/aes_ak/iv,
   - pre-seeds the token cache so workers skip re-login,
   - `register_account()` + one `account_loop_guest` task per bot,
   - `finally:` clears `creating` flag.
4. UI polls `/api/progress` → progress modal (`_renderLaunchProgress`) → then `/api/teams` for the live guild cards.

### B. Login (`br_engine.process_account_uid_pass`)
- `_gen_*` helpers build the register/login protos (device id, signature, app version from Play Store scrape via `google-play-scraper`).
- `gl_major_login()` → base64+protobuf `MajorLogin` POST to `/majorlogin`; response carries JWT + region/server config.
- `_check_majorlogin_ban()` sniffs the response for ban codes → returns `'BANNED'` and the loop stops permanently.
- `gl_get_login_data()` → `/getlogindata` → `server_url`, `functional_addrs`, `informational_addrs`, `aes_ak` (session AES key), `iv`, `server_time`, level/exp/nickname.
- Result cached in `token_cache.json` (TTL 6 h) so restarts don't re-login.

### C. Client handshake (TCP)
- `build_tcp_startup_packet(...)` builds the encrypted startup frame for two channels: `'OnLine'` (game) and `'ChaT'` (informational).
- Frame crypto stack: `encode_header` + `crc7_buff` + `sv_frame` (TEA-CBC over `build_padded`) + `oicq_unpad` on decode. **This is a QQ/OICQ-derived framing**, hence `msg_key`, `layout`, `vseq`, `svri` in `try_header`/`decode_packet`.
- `functional_battle_royale()` opens the TCP connection, then loops: read frame → `classify()` → `reply_for()` (ACK/PING/HELLO) → decode protobuf → dispatch to squad/match logic.

### D. Squad formation
- `_get_team_state(group_id)` returns a per-group dict `{peers, leader_uid, epoch, lock, team_code, pk_code, searching, ...}`; peers join with `_team_member_join`.
- `_team_coordinator()` blocks until **`len(peers) >= TEAM_BOTS` (4)** — the leader is `ts['leader_uid']`; leader election is by whichever account's worker registered first in that group (epoch-protected).
- Leader sends `create_team()` (opcode `JXETeam`) → server returns `team_code`/`pk_code` → `invite_player_in_team()` for each peer → peers `accept_team_invite()` → `ready_for_game()`.
- Peer side handled in `_handle_team_invite()` (`br_engine.py:3085`) which parses the roster (`_parse_team_roster`) and auto-accepts.

### E. Match lifecycle
- `start_match_team()` → server replies with match info; `play_game(server_ip_port, ..., match_code, udp_key)` spawns.
- `play_game` opens a UDP socket to the match server, sends `build_match_startup_packets`, then runs until match end / `MATCH_IDLE_TIMEOUT`:
  - `movement_worker` / `auto_move_loop` — `build_movement_packet_2001` with slot/pos/vel/tick state machine (`MovementTracker`, `MoveState`) and adaptive interval `_adaptive_move_interval()`,
  - `send_anti_afk_fire()` — periodic `RUDP_START_FIRE` (104) so the client isn't flagged AFK,
  - `keepalive_ping()` — RUDP pings,
  - on completion: `trigger_post_match_refresh()` → `refresh_account_profile()` (re-reads clan/level/exp) and `bot_state.increment_match()`.
- Enforcement of concurrency: `br_engine.MAX_CONCURRENT_MATCHES` (default **0** = unlimited), adjustable at runtime from the admin panel.
- Reconnect: `max_reconnects=10`, region rotation (`region_index`, `current_search_region`), `bypass_*_jitter()` sleeps sprinkled through the loop to look human.

### F. Guild (clan) join + glory accounting
- `run_account_worker()` before the match loop: builds both startup packets, then if `clan_override`/`AUTO_JOIN_CLAN` → `join_clan(jwt, clan_id)` (`/Clan` API with `_create_clan_payload`), 2 attempts (1 s, 15 s), persists done-set in `clan_state.json` so it's not retried.
- Optional `USER_GAME_UID` → `_cap_friend_loop` auto-approves friend requests from that UID every 20 s.
- Glory numbers: `fetch_clan_info_live(clan_id)` hits `infoClan` proto endpoint; results cached in `_clan_info_cache` + persisted to `clan_history.json` with `initial_total_glory` / `initial_weekly_glory` / `weekly_baseline_locked` so the UI can show **gained** rather than raw totals. `_resolve_weekly_baseline()` derives the weekly baseline when the history is incomplete (several heuristics chained — fragile but works).
- `/api/stats` and `/api/teams` merge: clan info + per-bot live state + `member_glory` map → the dashboard's guild cards and glory charts.

---

## 5. API surface (grouped)

**Public/unauth:** `/api/ping`, `/api/stats`, `/api/state`, `/api/progress`, `/api/logs/clear`, `/api/teams`, `/api/team/action`, `/api/team/delete`, `/api/account/{add,delete,refresh,pause,pause_all,restart}`, `/api/create_team`, `/api/clan/info`, `/api/notices`, `/api/auth/register`

**User (session):** `/api/auth/{login,logout,me}`, `/api/user/{redeem,start_guild,change_password,squad_info,history}`, `/api/clan/reset_baseline`

**Admin (session + `is_admin`):** `/api/admin/{login,coupons,coupon/create,coupon/delete,users,user/action,credits/add,notices,notice/create,notice/dismiss,stats,history,squads,settings,bulk,logs}`

Pages: `/` → login, `/dashboard`, `/index` → live console, `/admin-panel`. Static `/assets/`.

---

## 6. UI analysis (what you'd be modifying)

**Good news:** every UI is a single self-contained HTML file — inline `<style>`, inline `<script>`, no build step, no framework, no bundler. Fonts come from Google Fonts (external, network). Data flow is `fetch → render functions → innerHTML`.

**Bad news — this is the biggest maintenance problem in the repo:** `dashboard.html` has **~15 stacked `<style>` blocks** that override each other, many with the *same* `:root` variables redefined 6+ times, then a "final hook" layer (`#hook-brand-final`) that re-skins everything again, plus `!important` overrides on `html, body`. Same pattern in `login.html`, `admin.html`, `index.html`. It is an archaeological dig of previous redesigns — the visible theme is a neo-brutalist cream/red "HOOK" look with hard black borders and offset shadows.

Key UI regions in `dashboard.html`:

| Region | Element / functions |
|---|---|
| Shell + intro | `.shell`, `section.nb-intro`, inline SVG bot mascot |
| Tabs | `.tab-page` (`page-home`, `page-coupons`, `page-history`, `page-account`), `switchTab()` |
| Guild grid | `renderGroups()`, `renderClanBundleParts()`, `renderGuildCard()`, `_patchSlot()` (diff-patch + `animateGloryNumbers()`) |
| Glory chart | `renderGloryChartCard()`, `_resolveGloryMetrics()`, `_calcWeeklyInit()` |
| Modals | launch progress (`_renderLaunchProgress`, `lm-*` ids), squad info (`showSquadInfo`), details (`showGuildDetails`), `uiConfirm()` |
| Polling | `loadBots()` (~`/api/stats` + `/api/teams`), `loadMe()`, `checkNotices()`, `loadHistory()` |
| Notices | `checkNotices()`, `tuwucLink`/`tuwucNotice` (Telegram invite injection in `notices.json`) |
| Toasts | `toast(msg, type)` |
| Icons | `animated-svg-icons` script: replaces `<i class="fa-*">` with inline SVG (`decorate()`, `scan()`) |

Admin panel: password gate → `showAdminContent()` → `refreshAll()`; tabs for stats/logs/squads/users/coupons/notices/settings; `adminConfirm()` prompt helper; engine settings write straight into `br_engine` globals.

> Note for a redesign: because the themes are layered `:root` overrides, the cleanest path is to **rewrite the CSS wholesale** (one token block + one component layer) rather than appending a 16th override block. All JS hooks are `id`/class based and can be preserved.

---

## 7. Security & robustness findings (important before you ship anything)

1. **Broken access control — the worst issue.** These are unauthenticated but fully privileged:
   - `/api/teams` (dumps every squad + bot credentials metadata), `/api/team/action` (pause/restart any squad), `/api/team/delete` (kills squads),
   - `/api/account/{add,delete,pause,restart,refresh}`, `/api/create_team` (**spawns real bots with arbitrary clan_id/region** — free credits bypass),
   - `/api/stats` + bot tokens/`aes_ak` leak in the response.
   Anyone who can reach the port can drive the whole bot farm and burn guest accounts. `api_start_guild` *is* gated, but the same work is reachable through `/api/create_team`.
2. **No rate limiting / CSRF** on any endpoint; cookies use `SameSite` default, no token.
3. **`ADMIN_PASSWORD` defaults to `"STR"`** and `load_users()` *re-writes the admin hash from that default on every load* — so changing the admin password in the UI is silently reverted (unless the env var is set). README says "change the default password"; the code cannot honour that.
4. **Secrets in plain JSON** — `token_cache.json`, `teams/group_*.json` hold JWTs, guest passwords, AES keys, IVs unencrypted; `devices.json` holds device fingerprints.
5. **Passwords hashed with raw SHA-256, no salt** (and the sample `users.json` ships with real hashes).
6. **No persistence layer discipline** — writes from `app.py` and `br_engine.py` race on the same files (`_atomic_write_json_sync` helps but not everywhere); process restart loses `paused` state.
7. **Regional IPs/config hardcoded** (`202.81.106.94:39699`, `1.132.21`, `OB55`) and region list hardcoded in the UI.
8. **`MAX_CONCURRENT_MATCHES = 0`** means "unlimited" — easy way to get all the accounts banned at once.

### Legal / ToS reality check
This automates a game against Garena's ToS: fake account generation, protocol spoofing, and match participation without a human. Expect **account/guild bans**, and in some jurisdictions distribution is a legal risk. Keep it private, don't sell access, and never expose the panel on a public IP without at least the auth fixes above. That is a decision for you — I'm noting it, not blocking you.

---

## 8. Where changes are cheap vs expensive

| Want to change | Cost | Where |
|---|---|---|
| Theme, colours, layout, cards, modals | **Cheap** — pure HTML/CSS | `templates/*.html` |
| New stat/metric on dashboard | **Cheap** — add key to `api_stats`/`api_teams`, render in JS | `app.py` + `dashboard.html` |
| Add/remove a page or tab | **Cheap** — `switchTab()` + a `tab-page` div | `dashboard.html` |
| Branding: name, logo, mascot, links | **Cheap** — text/SVG + `#hook-brand-final` | all templates |
| Auth/credits/coupon rules | Medium — touch `load_users`/`api_start_guild` | `app.py` |
| Engine tuning (concurrency, timeouts, region rotation) | Medium — admin settings already exist for 4 knobs | `br_engine.py` globals |
| Squad/match protocol logic | **Expensive / brittle** — packet layouts, opcodes, crypto | `br_engine.py` |
| Adding account login types (Facebook/Google) | Expensive | `guest_generator.py` + login flow |
| Real database instead of JSON files | Medium but touches everything | everywhere |

---

## 9. Suggested first batch of work (when you tell me what you want)

1. **Security hardening pass** (recommended first): add a session-required decorator to the ~12 open routes, `set_cookie(httponly, samesite=Lax)`, fix `ADMIN_PASSWORD` re-hash bug, add a `?token=`/IP allowlist for the console endpoints.
2. **UI rebuild**: throw away the 15 override layers → one `tokens.css`-style block + components; keep every `id` and JS function name so nothing breaks. Can be done per-file (dashboard → admin → login → index).
3. **API cleanup**: split `app.py` into `routes/`, `state/`, `services/` — makes future backend edits sane.
4. **Observability**: a real log ring buffer endpoint + per-bot error counters (right now failures are swallowed by bare `except: pass` in ~60 places).

---

### Summary in one paragraph
`app.py` is the SaaS shell (users, credits, coupons, sessions, JSON storage, ~45 routes) and `br_engine.py` is the Free Fire client reimplementation (HTTP login → TCP handshake with TEA/CRC framing → 4-bot squad election → UDP BR match with movement + anti-AFK). `guest_generator.py` mints the accounts. The UI is four standalone HTML files with layered, override-heavy inline CSS and vanilla-JS render functions — very easy to restyle, but restyling should replace the layer stack rather than add to it. The backend's critical weakness is that most control endpoints are unauthenticated, so any deployment is one open port away from being taken over.
