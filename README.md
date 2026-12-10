# ⚡ HAZU BOT — CONTROL PANEL

> Clean dark control panel for guild glory automation.
> Rebranded + re-skinned from the original JXE/HOOK build.

![Python](https://img.shields.io/badge/Python-3.x-6c7bff?style=flat-square&logo=python&logoColor=white)
![Self Hosted](https://img.shields.io/badge/SELF--HOSTED-YES-34d399?style=flat-square)
![Dashboard](https://img.shields.io/badge/WEB-DASHBOARD-8b5cf6?style=flat-square)
![Admin](https://img.shields.io/badge/ADMIN-PANEL-22d3ee?style=flat-square)

---

## 01 — WHAT'S IN THIS BUILD

| Area | Status |
|:---|:---|
| **UI rebuild** | ✅ Single-layer clean dark theme (replaces ~15 stacked legacy CSS layers) |
| **Rebrand** | ✅ HAZU BOT everywhere — login, dashboard, live console, admin panel, terminal logs |
| **Regions** | ✅ **10 regions** — BD, IND, ID, ME, PK, VN, TH, BR, NA, **SG (Singapore)** |
| **Assets** | ✅ New HAZU emblem + favicon (inline SVG, no external images or fonts) |

### Pages
| Route | Page |
|:---|:---|
| `/` | Login / Sign up |
| `/dashboard` | Guild control panel (launch squads, glory charts, squad controls) |
| `/index` | Live console / telemetry indexer |
| `/admin-panel` | Admin panel (users, credits, coupons, notices, engine tuning, logs) |

---

## 02 — REGIONS (10)

| Code | Region | Notes |
|:---|:---|:---|
| `BD` | Bangladesh | startup prefix `XX19` |
| `IND` | India | own client + prefix `XX14` |
| `ID` | Indonesia | prefix `XX19` |
| `ME` | Middle East | prefix `XX15` |
| `PK` | Pakistan | prefix `XX15` |
| `VN` | Vietnam | prefix `XX15` |
| `TH` | Thailand | prefix `XX15` |
| `BR` | Brazil | US/BR client line |
| `NA` | North America | US/BR client line |
| `SG` | **Singapore** | prefix `XX15`, SEA client fallback, SG language `en` |

The canonical list lives in **one place** — `SUPPORTED_REGIONS` in `app.py`:

```python
SUPPORTED_REGIONS = ["BD", "IND", "ID", "ME", "PK", "VN", "TH", "BR", "NA", "SG"]
DEFAULT_REGION = "BD"
```

* `GET /api/regions` returns the list + labels (used to validate the launch form).
* `GET /api/ping` now also reports `regions` / `default_region`.
* Launch endpoints (`/api/user/start_guild`, `/api/create_team`) normalise and
  **reject unsupported regions** via `_clean_region()`.
* Guest generation for SG uses the existing SG IP pool + area list in
  `guest_generator.py` (expanded with 2 extra IPs / 2 extra areas).

### SG test suite

```bash
python3 tests/test_sg_region.py   # 38 checks — catalogue, validation, packet prefixes,
                                  # login payload fields, guest-gen geography, launch pipeline
python3 tests/test_sg_http.py     # 16 checks — real HTTP: login -> start_guild(region=SG)
                                  # -> credits deducted -> team file -> /api/teams shows SG
```

Both run offline: only `AccountGenerator.generate_batch` (Garena registration) and the
bot/match worker are stubbed. Nothing is sent to Garena. See `tests/README.md`.

### Adding another region later
1. Add the code to `SUPPORTED_REGIONS` in `app.py`.
2. Add `"XX": "en"` to `REGION_LANG` in `app.py` and `br_engine.py`.
3. (optional) add `"XX": "https://client..."` to `REGION_CLIENT_URLS`.
4. (optional) add IPs/areas to `REGIONAL_IPS` / `REGIONAL_AREAS` in `guest_generator.py`.
5. Add `<option value="XX">XX - Name</option>` to the launch form, **or** rebuild
   the templates with `./build_ui.sh` after editing `build_ui.sh`.

---

## 03 — UI / THEME

* **One stylesheet.** The theme is a single token + component layer injected
  inline as `<style id="hazu-theme">` into every template. The old
  `HOOK`/neo-brutalist override stack is gone.
* **No external dependencies in the UI** — no Google Fonts, no CDN.
  Icons are inline SVG (the old `fa-*` names are kept as hooks and rendered
  by an inline stroke-icon set), the mascot is inline SVG, the emblem is
  `assets/hazu-emblem.svg`.
* **Design tokens** (edit in `hazu-theme.css` → `:root`):
  `--hz-bg #080a0f`, `--hz-surface #10141c`, `--hz-accent #6c7bff`,
  `--hz-accent-2 #8b5cf6`, `--hz-cyan #22d3ee`, `--hz-green #34d399`,
  `--hz-amber #fbbf24`, `--hz-red #f87171`.
* Responsive down to 360 px; admin sidebar collapses to a drawer with the
  legacy bottom nav reusing the same links.

### Rebuilding the templates
The templates are generated from the pristine originals so the transformation
is reproducible:

```bash
./build_ui.sh          # rebuilds templates/*.html from backups/templates + hazu-theme.css
```

`build_ui.sh` = `apply_hazu_ui.py` (CSS replacement, rebrand, logo swap) +
small structural patches (region option, emblem/favicon, topbar brand).

> Edit `hazu-theme.css` (kept at `/home/user/hazu-theme.css`, the source of
> truth used by `apply_hazu_ui.py`) and re-run `./build_ui.sh`.
> `backups/templates/` holds the untouched originals — keep it.

---

## 04 — RUN

```bash
git clone <your-fork> hazu-bot
cd hazu-bot
pip install -r requirements.txt
python app.py
```

Server: `http://localhost:20000` (override with `PORT` / `SERVER_PORT` env var)

| URL | Purpose |
|:---|:---|
| `http://localhost:20000/` | Login |
| `http://localhost:20000/dashboard` | Guild panel |
| `http://localhost:20000/index` | Live console |
| `http://localhost:20000/admin-panel` | Admin panel |

**Admin password** = `ADMIN_PASSWORD` env var, default `STR`.

> ⚠️ Set `ADMIN_PASSWORD` **before first run**. `load_users()` re-syncs the
> admin hash from that variable on every load, so changing it in the UI will be
> reverted unless the env var is set.

```bash
ADMIN_PASSWORD='your-strong-password' python app.py
```

---

## 05 — FIRST-RUN CHECKLIST

```text
[ ] Set ADMIN_PASSWORD env var
[ ] Open /admin-panel → Engine → set Max Parallel Matches (0 = unlimited, be careful)
[ ] Launch a test squad on SG with 1 bot before running a full squad
[ ] Delete demo files if present: teams/group_*.json
```

---

## 06 — KNOWN ISSUES INHERITED FROM THE ORIGINAL CODEBASE

These were **not** part of the UI/region task, but they matter if this is
exposed beyond localhost:

1. **Unauthenticated control endpoints** — `/api/teams`, `/api/team/action`,
   `/api/team/delete`, `/api/account/*`, `/api/create_team`, `/api/stats`
   (leaks tokens). Anyone who can reach the port can drive the bot farm.
2. Passwords are unsalted SHA-256; sessions are in-memory cookies.
3. JWTs / AES keys / guest passwords stored in plaintext JSON.
4. The engine automates Free Fire against Garena's ToS — expect bans.

Say the word and the next pass can harden the API surface.

---

## 07 — DISCLAIMER

Independent community project. Not affiliated with, endorsed by, or associated
with Garena or Free Fire. All trademarks belong to their respective owners.
Use at your own risk and comply with applicable terms and laws.

Original engine source: JXE NEXAS (Itz-Jahid-X).
