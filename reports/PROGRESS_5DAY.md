# 5-Day Deadline — Daily Progress Reports

**Deadline received:** 2026-12-11 (5 days). **Order:** Priority 1 (ban) → Priority 2 (in-match control).
**Rules in force:** no push without approval (local commits only), no unsupported claims,
no fresh-account/login experiments, evidence over speculation.

**Supervisor notification:** DRAFT READY — see Day 1 entry; delivery channel pending
(no messaging app is connected to this session; see open items).

---

## Day 1 (2026-12-11)

### Priority 1 — Account bans

**Status: root cause INFERRED (high confidence), corrective work started, verification blocked on one network test.**

Evidence state (unchanged from report §9, re-verified today):

| Fact | Class |
|---|---|
| 6/6 bans occurred at a **fresh MajorLogin**; 0 bans on cached-token logins | CONFIRMED (accounts.json + logs) |
| Every ban immediately preceded by a **failed pre-login NLE upload** | CONFIRMED (log excerpts) |
| Real client sends `SendBeforeLoginEventLog` **before** MajorLogin | CONFIRMED (metadata method + COW-EventLogger tag) |
| Garena HTTP tier (loginbp / clientbp / nanetwork / ppmainecoonghj) returns **blanket HAProxy 503** to this egress — today re-verified: 5/5 hosts 503, `bdnetwork` connect-fail | CONFIRMED (probe, today) |
| `version.ggwhitehawk.com/live/ver.php` → **200** (remote_version 1.134.21, OB55) | CONFIRMED (probe, today) — version config fetch is healthy; only the login/NLE tier is blocked |
| NLE has **never** returned HTTP 200 in any log in this workspace | CONFIRMED (log grep) — the 6/6 correlation is therefore **confounded**: "NLE missing" and "this egress IP is flagged" are not yet separable |
| Root cause: MajorLogin without pre-login telemetry → protection-bypass ban | INFERRED (high) — server-side logic unobservable |
| Alternatives still open: egress-IP reputation, device fingerprint, payload drift | UNKNOWN (not dismissible) |

**Corrective changes made today (commit `e827ad9`, local only):**
Audit of *every* fresh-MajorLogin call site found **3 unguarded paths** (the safeguard
`d2ff814` only covered `process_account_uid_pass`):

1. **`br_engine.process_account_token`** — NLE was fire-and-forget (`ensure_future`)
   so MajorLogin did not wait for it; also referenced an undefined `uid` (latent
   NameError). Fixed: awaited gate identical to the uid path (10 s timeout,
   withhold on failure, `HAZU_FORCE_LOGIN=1` break-glass) + `uid = str(oid)`.
2. **`guest_generator.create_one`** (account registration) — MajorLogin ×3 with **no
   NLE at all**. Fixed: awaited gate before the first MajorLogin; aborts the
   registration attempt with `[LOGIN-GUARD]` on NLE failure. New helper
   `network_log_event_sync` runs the upload in its own loop + fresh HTTP client
   (never touches the main loop's shared client cross-loop).
3. **`app.py` local `process_account_uid_pass`** (defense-in-depth; currently only
   reachable from a dead local loop) — added the same gate before `gl_major_login`.

Dead code noted (not called anywhere): `br_engine.gl_major_login`.

**Tests:** `test_login_guard` extended to **17/17** (token path: NLE-fail→no MajorLogin,
NLE-ok→MajorLogin, break-glass; sync-wrapper; guard markers on all paths).
Full suite: **22 files, FAILF=0**. `test_eventlog` marker updated to the new gate semantics.

**Operational safety today:** no fresh logins attempted; live process stays on cached
sessions; squad remains PAUSED (0 invites); `HAZU_FORCE_LOGIN` not set in the live
run config; no new bans (still 6).

### Priority 2 — In-match control

**Not started, by design** (blocked until P1 reaches verified resolution). Existing
state: cmd899 dual-frame fix live-untested (§8/§12); invite wall open (§15/§18);
`{3:x}` reply-field semantics still to decode (§19.7).

### Day 1 blockers / open items (need supervisor or user action)

1. **DECISIVE BAN TEST (pending since §16):** run the same NLE/MajorLogin-URL curl
   **from a home network** (not this datacenter egress):
   - `curl -s -o /dev/null -w '%{http_code}' -X POST --data-binary '' https://nanetwork.ggblueshark.com/NetworkLogEvent`
   - `curl -s -o /dev/null -w '%{http_code}' -X POST --data-binary '' https://loginbp.ppmainecoonghj.com/Ping`
   - 200/404 ⇒ this egress IP is de-prioritized/flagged (IP-reputation branch);
     503 ⇒ upstream outage (wait-and-monitor branch). Either way the guard now
     withholds risky logins; the result selects the *documented* resolution text.
2. **Supervisor notification channel** — no Slack/email/etc. connected; draft ready
   (below), delivery method to be chosen.
3. Optional later (single, sanctioned, NOT an experiment): one fresh login with the
   fixed guard + working NLE from a clean network to validate the root cause —
   requires explicit approval; no fresh accounts will be created for this.

### Supervisor notification draft (Day 1)

> 5-day deadline acknowledged; work ordered ban-first. Day 1: (a) root cause for the
> account bans remains "fresh MajorLogin without pre-login telemetry" — 6/6 temporal
> correlation, client behavior confirmed from metadata; server-side logic unobservable,
> alternatives (IP reputation, fingerprint, payload drift) kept open. (b) Audited every
> fresh-MajorLogin path and closed 3 unguarded ones (commit e827ad9; tests 17/17;
> suite 22/22 green). (c) Current blocker: Garena's HTTP tier answers this datacenter
> IP with blanket 503 (re-verified today); the decisive home-network probe is pending.
> No new bans; no risky logins; cached sessions only; squad paused. In-match control
> not started until ban work reaches verified resolution, per instruction. Next report
> tomorrow.

### Day 1 addendum — home-network probe RESULT (received 2026-12-11)

| Endpoint | Datacenter egress (§16/§20) | **Home network (user probe)** |
|---|---|---|
| `nanetwork.ggblueshark.com/NetworkLogEvent` | 503 | **503** |
| `nanetwork.ggblueshark.com/LogEvent` | 503 | **503** |
| `loginbp.ppmainecoonghj.com/Ping` | 503 | **503** |
| control `example.com` | 200 | **200** (network healthy) |

**Discriminator outcome → UPSTREAM/REGIONAL TIER OUTAGE branch.** The blanket503 is
NOT specific to the datacenter IP: a clean home network in the same region gets the
identical answer, while general internet works. Per-IP reputation of this egress as
the *sole* explanation is therefore refuted for the current state; the guard
(withhold fresh MajorLogin while NLE fails) remains the correct handling for both
networks.

**Honest residuals (not claimed away):**
- The ban-time (10:53 / 16:10) state was *different*: MajorLogin then returned verdicts
  from this egress while NLE was already failing (404→503) — i.e., the two channels
  were in different states at ban time. We cannot retroactively test whether home NLE
  returned200 back then; the6/6 NLE-ban correlation stays **inferred-high, not proven**.
- With the tier503 everywhere, **no network can currently validate an NLE success** —
  fresh logins remain withheld on all paths until the tier recovers. This is the
  intended safe state, not a workaround.

**Next (P1):** background monitor probes NLE/login/version endpoints every30 min
(`reports/nle_monitor.log`); on first NLE200/404 recovery → re-run the probe pair,
then (only with explicit approval) plan the single sanctioned validation login.
No fresh-account experiments; no login attempts while the tier is503.

**Updated supervisor draft line (replace the blocker sentence in the draft above):**
> (c) Home-network probe done: Garena's login/NLE HTTP tier returns503 to BOTH the
> datacenter and a clean home network (controls200) → upstream/regional outage
> branch; guard holds everywhere; monitor running for recovery. The6/6 NLE-ban
> correlation remains high-confidence inference; no ban fix is claimed until the
> tier recovers and a validated NLE success is observed.

## Day 2 (2026-12-13) — official-client HTTP re-trace + NLE alignment

**Done (P1, concrete implementation):**
- IL2CPP request chain fully traced on the shipped `libil2cpp.so` (method→VA map
  v2,324,247 methods): sender → HttpManager enqueue@0x8b4e9a4 →
  CreateRequest@0x82c3ecc (URL = `EscapeUriString(url+cmd)`, body by reqDataType:
  protobuf / LitJson-UTF8 / none, optional Encrypt) → queue →
  `UnityHttpRequest.Start@0x82c2b74` = UnityWebRequest ctor(url, **POST**) +
  UploadHandlerRaw + **3 fixed headers: `Authorization: Bearer <t>`,
  `X-GA: v1 1`, `ReleaseVersion: <cfg>`** + customHeaders loop → SendWebRequest →
  state machine0..4 → OnEventLogSent (bounded failed-log cache). Report §21.
- Trigger census:133 dispatcher callers; **Ping(4) sender =
  UIModelConnectionReport.OnDectectionTaskFinished** (cmd lowercased on that
  sender only); NLE/LogEvent = EventLogger family, both paths per flush.
- **Corrections implemented** (br_engine `network_log_event`): Content-Type →
  `application/octet-stream` (official UploadHandlerRaw default); removed
  undocumented `X-Unity-Version`, `X-GA-SV`, `Accept`, `Accept-Encoding` from the
  NLE path only (loginbp/Garena sets untouched — capture-based). Guard untouched.
- **Tests:** new `tests/test_nle_http.py` (33 checks: exact URLs, POST, header
  set + forbidden-header absence, body wire bytes + types, version consistency,
  200/4xx/503/exception handling, **e2e: real NLE503 → MajorLogin withheld**);
  one stale expectation in `test_network_log.py` updated. **Full suite:23 files
  OK, FAILF=0.** No logins, no live experiments.
- Unknowns logged in §21.6: customHeaders contents (statics indirect), enum box
  value encoding (path names remain CONFIRMED), NLE encrypt flag. HTTP tier still
  503 (monitor running) — format match ≠ acceptance; no ban fix claimed.

**Next:** watch `reports/nle_monitor.log` for tier recovery → re-probe pair →
(only with approval) single sanctioned validation login; begin In-Match Control
only after P1 verified resolution.

**Phase 1–4 complete (2026-12-13).** Root cause found with live evidence: Garena's edge **503s empty/garbage `ReleaseVersion`** and **400s the AES+protobuf body** — only the JSON schema `{"event_type":"<NAME>","event_payload":"<str>"}` + a valid OB ReleaseVersion returns **200** (report §22). Implemented: never-empty ReleaseVersion resolution, JSON body, send_ping ReleaseVersion, corrected monitor; tests updated to the verified contract; guard untouched (17/17). **Live validation all green** (evidence `reports/live_validation_2026-12-13.log`): real endpoints 200 ×4, negative control 503, real `network_log_event`/`send_ping` → True with cached tokens (zero logins), restart survived with 0 logins, suite **23/23 FAILF=0**. Committed locally as `258176c` (8 files, push gate satisfied). **PUSH BLOCKED**: this sandbox has no GitHub credentials (no credential helper, no SSH key, no token, no gh CLI) — `git push origin main` fails with `could not read Username for 'https://github.com'`. Remaining work: push `258176c` once a PAT/credentials are provided (remote `origin/main` is at `44dd319`, local is 14 commits ahead); no CI workflows exist on `origin/main` (`.github` absent), so there is no CI run to confirm.
