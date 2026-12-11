# HAZU BOT — How to run (tested on a clean clone)

Repo: https://github.com/AlexaInc/Free-Fire-Glory-Bot

Verified: fresh `git clone` → `pip install -r requirements.txt` → `python app.py`
→ all 4 pages return 200, `/api/regions` returns 10 regions incl. `SG`,
`tests/` 38/38 + 16/16 pass.

---

## 0. Requirements

| Need | Notes |
|---|---|
| Python **3.10 – 3.13** | tested on 3.13.18 |
| Git | to clone |
| 512 MB+ RAM | more if you run many squads |
| Linux VPS / Windows / macOS | Linux preferred (uvloop is used if present) |
| Port **20000** free | or set `SERVER_PORT` / `PORT` |

---

## 1. Clone

```bash
git clone https://github.com/AlexaInc/Free-Fire-Glory-Bot.git
cd Free-Fire-Glory-Bot
```

---

## 2. Install dependencies

**Linux / macOS**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

**Windows (PowerShell)**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt
```

If `pip install` fails on `protobuf`, force the version the bundled `*_pb2.py`
files were generated with (7.35.1):

```bash
pip install "protobuf==7.35.1"
```

---

## 3. Set the admin password (do this FIRST)

The code re-syncs the admin hash from the `ADMIN_PASSWORD` env var **every time
users.json is loaded**. If you change the password in the UI without setting
this, it gets reverted to the default `STR`.

**Linux / macOS**
```bash
export ADMIN_PASSWORD='pick-a-strong-password'
```

**Windows**
```powershell
$env:ADMIN_PASSWORD = "pick-a-strong-password"
```

Optional overrides:

| Env var | Default | Meaning |
|---|---|---|
| `SERVER_PORT` / `PORT` | `20000` | web port |
| `ADMIN_PASSWORD` | `STR` | admin login password |

---

## 4. Start it

```bash
python app.py
```

You should see:

```
========================================================
            H A Z U   B O T   -   C O N T R O L
        Guild Glory Automation · Clean Dark Build
        Regions: 10 (BD, IND, ID, ME, PK, VN, TH, BR, NA, SG)
========================================================
[HAZU OK] HAZU BOT Control Panel Online -> http://localhost:20000
```

Open:

| URL | Page |
|---|---|
| `http://localhost:20000/` | Login / Sign up |
| `http://localhost:20000/dashboard` | Guild control panel |
| `http://localhost:20000/index` | Live console |
| `http://localhost:20000/admin-panel` | Admin panel |

Default login: user `admin`, password = your `ADMIN_PASSWORD` (or `STR`).

---

## 5. First run checklist

```
[ ] ADMIN_PASSWORD exported before first start
[ ] /admin-panel → Engine → Max Parallel Matches (0 = unlimited, be careful)
[ ] Test ONE bot on your region before a full 4-bot squad
[ ] Confirm teams/ is writable (squads are stored as teams/group_*.json)
```

Launching a squad costs **1 credit per bot** (new users start with credits from
`users.json`; admin account has 999999).

---

## 6. Run it as a service (VPS)

**systemd** — `/etc/systemd/system/hazu.service`

```ini
[Unit]
Description=HAZU BOT Control Panel
After=network-online.target

[Service]
Type=simple
User=hazu
WorkingDirectory=/opt/hazu-bot
Environment=ADMIN_PASSWORD=your-strong-password
Environment=SERVER_PORT=20000
ExecStart=/opt/hazu-bot/.venv/bin/python app.py
Restart=always
RestartSec=5
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now hazu
sudo journalctl -u hazu -f          # live logs
```

**nginx reverse proxy** (optional, so you don't expose :20000 raw)

```nginx
server {
    listen 80;
    server_name panel.example.com;

    location / {
        proxy_pass http://127.0.0.1:20000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

> ⚠️ Before putting this on a public domain, read the **Security** section below.
> Several control endpoints are unauthenticated in the upstream code.

---

## 7. Keeping it updated

```bash
cd Free-Fire-Glory-Bot
git pull
pip install -r requirements.txt   # in case deps changed
sudo systemctl restart hazu
```

Your data lives in these files — **back them up before pulling** if the repo
ships new default versions:

```
users.json  teams/group_*.json  clan_history.json  clan_state.json
coupons.json  notices.json  token_cache.json
```

---

## 8. Tests (no network needed, no accounts created)

```bash
python3 tests/test_sg_region.py     # 38 checks
python3 tests/test_sg_http.py       # 16 checks — real HTTP round trip
python3 tests/test_mode_env.py      # 46 checks — match mode + player environment
python3 tests/test_match_flow_regress.py   # 34 checks — match-flow defect regressions
```

Offline **protocol harness** (mock Garena TCP gateway + UDP match server, no real
accounts, no network):

```bash
SOLO=1 python3 tests/harness_match_flow.py all          # 1 bot, gateway -> UDP -> movement
SOLO=0 python3 tests/harness_match_flow.py room-desync  # 4-bot squad, per-bot rooms
```

All three stub only the Garena registration + match worker. Use them to confirm a
deploy is healthy after any edit.

---

## 9. Rebuilding the UI (optional)

The HTML in `templates/` is already built — you do **not** need this to run.

If you change `hazu-theme.css`:

```bash
./build_ui.sh          # regenerates templates/*.html from backups/templates + hazu-theme.css
```

`build_ui.sh` runs two passes:

1. `apply_hazu_ui.py` — strips legacy CSS, rebrands, injects `hazu-theme.css`
2. `apply_ui_patches.py` — SG region option, **Match Mode** select, **Player
   Environment** toggle, mode/env chips on the squad card and details modal

`backups/templates/` holds the pristine originals — keep that folder.
Font Awesome is bundled locally in `assets/fontawesome/` (no CDN), so icons work
offline and behind a firewall.

---

## 9c. Switching the mode of a running squad

On the dashboard each squad card shows a **mode pill** — click it to queue a switch:

```
[BR RANKED ↻]  ->  click  ->  [BR RANKED ↻] [CS RANKED → NEXT MATCH]
```

The switch is queued, **not** applied mid-match: the squad finishes its current
match, and the new `mode_id` / `match_mode` / CS flag is used from the next
create-team + start-match cycle onwards. The choice is persisted into
`teams/group_*.json` so it survives a restart. Log line:

```
[MODE] Squad mode switch applied: BR Ranked -> CS Ranked (uid 1000…, mode=1 match_mode=2 cs=1) — takes effect from this match cycle
```

API: `POST /api/team/action {"group_id": "...", "action": "set_mode", "mode": "CS_RANKED"}`

## 9d. Match-flow behaviour worth knowing

See `MATCH_FLOW_ANALYSIS.md` for the full evidence trail. Short version:

* **Squad room consensus** (`SQUAD_ROOM_CONSENSUS`): each bot has its own gateway
  connection, so Garena can hand out a different room per bot. The leader publishes
  its room, members adopt it, and any mismatch is logged as `[SQUAD] ROOM DESYNC`.
* **Bootstrap movement**: if the match server never sends the bot its own state
  (this is what made bots look AFK and drop back to the squad), movement starts
  anyway after `AUTO_MOVE_SPAWN_TIMEOUT` (15 s).
* **Packet hygiene**: post-handshake ACKs and echoed PINGs are no longer answered —
  replying to them created an ACK/PING flood (measured 362k packets in 15 s).

## 9b. Match mode and player environment

Two launch controls sit on the dashboard, above Region / Clan ID:

| Control | Values | What it changes |
|---|---|---|
| **Match Mode** | `BR Ranked` (default), `CS Ranked` | `mode_id`, `match_mode` and the CS flag inside the create-team / start-match / join packets |
| **Player environment** | `Mobile` (default), `Tablet`, `Emulator` | The device fingerprint sent at login: model, GPU renderer, GL version, Android build, CPU, screen size, RAM |

Mode ids used:

| Mode | `mode_id` | `match_mode` | `cs_flag` |
|---|---|---|---|
| BR Ranked | 1 | 1 | 0 |
| CS Ranked | 1 | 2 | 1 |

Both choices are sent with the launch request, validated server-side
(`_clean_mode` / `_clean_env` — anything unknown silently falls back to
`BR_RANKED` / `mobile`), stored in the squad file (`teams/group_*.json`), and
applied per account by `br_engine.set_account_launch_profile()`. They are also
remembered in the browser and shown as chips on each squad card.

Machine-readable catalogue: `GET /api/launch_options`.

> Both controls only change *what the client claims*. They do not guarantee
> Garena will accept the join or place the squad in a CS lobby.

---

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| `ModuleNotFoundError: aiohttp` | venv not active / deps not installed |
| `Address already in use` | `SERVER_PORT=20001 python app.py`, or kill the old process |
| `protobuf` / `descriptor` error | `pip install "protobuf==7.35.1"` |
| Admin login rejects password | you changed it in UI but `ADMIN_PASSWORD` still `STR` → set env var and restart |
| Dashboard loads but unstyled | `templates/*.html` must contain `<style id="hazu-theme">`; if not, run `./build_ui.sh` |
| Squad shows `CONNECTING` forever | region/guest login failing — check console log for `[LOGIN]` / `[BANNED]` lines |
| `too many open files` | raise `LimitNOFILE` (the app tries 65535 at startup) |

---

## 11. Security — read before exposing

Inherited from upstream and **not** changed by the UI work:

1. **Unauthenticated control endpoints**: `/api/teams`, `/api/team/action`,
   `/api/team/delete`, `/api/account/*`, `/api/create_team`, `/api/stats`
   (leaks tokens). Anyone reaching the port can drive the bot farm.
2. Passwords: unsalted SHA-256. Sessions: in-memory cookies.
3. JWTs / AES keys / guest passwords stored in plaintext JSON.
4. Automating Free Fire breaks Garena's ToS — expect account/guild bans.

**Minimum:** bind behind nginx + basic-auth or a VPN, or add a session guard to
those routes (say the word and that can be the next pass).

---

## 12. Disclaimer

Independent community project. Not affiliated with Garena or Free Fire.
All trademarks belong to their respective owners. Use at your own risk.
