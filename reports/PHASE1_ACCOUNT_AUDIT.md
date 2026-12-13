# Phase 1 — Account State Audit, Cleanup & Test-Account Configuration

**Date:** 2026-12-13 · **Scope:** `accounts.json`, `token_cache.json`, `teams/*.json`
**Backup (before any change):** `backups/state_2026-12-13/` — `accounts.json` md5 `4c411516df411909b702d606ad069502`, `token_cache.json` md5 `403065da04cd25fce13f89b0aad0a2f0` (both verified identical to pre-clean state), plus full `teams/` copy.

## 1. Audit findings

### 1.1 `accounts.json` — 340 records (credential source of truth)
| Check | Result |
|---|---|
| Duplicates (uid / account_id / name / password) | **0** — all unique |
| Required-field completeness (uid, password, account_id, name, region, jwt_token, server_url, aes_ak, iv_i, activation, activated, status) | **340/340 complete** |
| Status / activation | all `ACTIVE`, activation flags all `(True, True)` |
| Regions | BD 336 · NA 4 |
| Banned (quarantined, untouched) | **6** — uids `8554281632, 8554422489, 8554422905, 8554449011, 8554494183, 8558962410` (source `majorlogin`, reason `protection bypass`) |
| Session JWT validity (server-issued `exp`) | **0 valid / 340 expired** |
| password_source | all `generated` (created 2026-12-11 → 2026-12-12) |

**No real-account deletion performed.** Banned flags left exactly as-is (quarantine path only).

### 1.2 `token_cache.json` — was 279 entries → **cleaned to `{}`**
| Check | Result |
|---|---|
| Stale/orphan entries | **1 orphan**: key `8554449092` not present in `accounts.json` (stale test entry) |
| Incomplete records | **26 missing `password`**, **1 missing `access_token`+`password`** (the orphan) |
| Invalid sessions | **279/279 expired** (server `exp`: min 16.3 h, median 39.2 h, max 42.6 h past) AND **279/279 past the code's own `TOKEN_CACHE_TTL` (6 h)** — every entry was already ignored by `cache_get()` |
| Orphan/validity cross-check | 0 cache uids outside accounts (beyond the one orphan), 62 accounts with no cache entry |

**Cleanup decision (evidence-based):** all entries were dead by *both* server-issued expiry and the code's 6 h TTL, so clearing removes only invalid sessions. Credentials remain in `accounts.json` (340 untouched); sessions repopulate on the next guarded login. Backup restored on demand.

### 1.3 `teams/` — 2 squad files (untouched)
| File | Region | Mode | Slots | Eligibility |
|---|---|---|---|---|
| `group_y1.json` | **BD** | CS_NORMAL | 4 | **4/4 clean** — every uid present in `accounts.json`, has jwt+password |
| `group_3101807266.json` | **NA** | BR_RANKED | 4 | **3/4 clean** — `8558962410` banned → launch-guard will run a squad of 3 |

**Eligibility issue reported (Phase 3 input, not silently fixed):** the NA squad cannot reach 4 eligible players without either (a) a 4th clean NA account — none exists (accounts.json has exactly 4 NA records, one banned) or (b) registering a new account *into the squad to replace the banned one* — explicitly prohibited. The NA squad therefore remains honestly 3-player; the compliant four-player roster is the BD squad `group_y1`.

## 2. Clean test-account configuration (for Phases 2–6)

### Primary four-player roster — `group_y1` (BD, CS_NORMAL, mobile)
| Slot | UID | Account ID | Nickname | Region | Status |
|---|---|---|---|---|---|
| Leader | `8554940354` | 19398454470 | STR_FF9RE | BD | clean, in accounts.json |
| M2 | `8555463415` | — | STR_YEIB2 | BD | clean |
| M3 | `8555211199` | — | STR_MCF4L | BD | clean |
| M4 | `8555540201` | — | STR_2NEO2 | BD | clean |

- Same region: **BD ×4** ✓ · exactly four participants ✓ · no banned members ✓
- Sessions: pre-clean JWTs expired (see §1.2) → Phase 3 performs validated session initialization (guarded login path, NLE-first) and records fresh sessions.

### Secondary squad (reported, not modified) — `group_3101807266` (NA, BR_RANKED)
3 eligible clean members; banned `8558962410` retained in file for audit, excluded at launch by the existing quarantine/launch-guard. **Not part of the four-player validation roster.**

### Spare pool
**327** clean, ACTIVE, credential-complete BD accounts not assigned to any squad (region-matched replacements if a participant fails mid-validation — same-region only, never a banned slot).

### Rules applied
1. No account deleted; no ownership/ban state modified.
2. Registration (Phase 2) creates *standalone* test accounts only — **never** used to replace a banned squad member.
3. Only `token_cache.json` invalid sessions were cleaned (backup md5-verified).
