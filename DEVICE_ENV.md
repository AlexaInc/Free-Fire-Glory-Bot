# Device Environment & MajorLogin Fingerprint (Bug B)

How account device classification works, what was broken, and the rules the
production server enforces on `MajorLogin` payloads. All server statements
below were verified live against the production login endpoint on **2026-12-11
(region BD, fresh guest account per probe)** — see `tools/diag_majorlogin_fields.py`.

## Bug B — what was broken

An "Emulator" squad launch produced accounts the server saw as **mobile
phones**. Three root causes, all fixed:

1. `app.create_four_accounts()` never forwarded `player_env` into
   `AccountGenerator.generate_batch()` — registration always picked a random
   phone from the mobile pool.
2. The emulator profile swap was partial: CPU/GPU/model/OS were overridden but
   the arch flags (`fields 73/79/81`) were hardcoded `2/2/"64"`, contradicting
   the profile's own x86 CPU (`is_arm64` rule in `guest_generator` now derives
   `73/79/81/74` from the processor string).
3. Autoload / account-restart paths dropped `mode`/`env` from the team files.

Fixes live in `guest_generator.py` (profiles + payload builder + batch
plumbing), `app.py` (launch/restart/autoload plumbing) and `br_engine.py`
(launch profile registry). Regression suite: `tests/test_device_env.py`.

## The MajorLogin screen check (server-side)

The server validates the **screen resolution (fields 12/13)** of a
`MajorLogin` payload against the static device blob sent earlier in
`MajorRegister` (field 22, opaque, `GGRE…` header — cannot be patched, its
omission makes `MajorRegister` return HTTP 500). DPI is not checked.

There are **two payload families**, and each family has exactly one accepted
resolution pair:

| Family | Built by | Used for | Accepted screen | Rejected examples |
|---|---|---|---|---|
| guest | `guest_generator.build_login_and_data_payloads` | account registration, `app.get_payload` re-login | **1666×750** | 1667/1668/1672×750, 1920×1080, 1080×2400, 720×1280 |
| engine | `br_engine._build_real_login_fields` | `br_engine.get_payload` / squad re-login | **1672×750** | 1666×750, 1080×2400 |

Everything else in the fingerprint is free: OS string, CPU (AMD Ryzen, ARM,
ARM64), GPU (SwiftShader, Mali, Adreno), memory (3702–8192), model
(`sdk_gphone64_x86_64`, `SM-X700`, …) were each accepted independently and in
combination (full emulator profile minus screen → accepted).

Both builders now **pin** their family's pair after applying the env profile
(comments at `guest_generator.build_login_and_data_payloads` and
`br_engine._build_real_login_fields`), so env-profile screens and random
device entries (the engine `dev_list` carries 2400×1080 etc.) can never break
a login. The catalogues (`PLAYER_ENVS` in all three modules) store the same
family-pinned values for coherence.

## Verification

- Offline: `tests/test_device_env.py` (57 checks) — payload pins, arch
  coherence, catalogue agreement, plumbing, restart paths.
- Production smoke (shipped code):
  - `create_one(player_env="emulator")` → accepted, `env=emulator` recorded.
  - `create_one(player_env="tablet")` → accepted.
  - engine-family `MajorLogin` for the emulator device (screen pinned
    1672×750) → accepted.

## Related known-good behaviour

- `fetch_version_config()` resolves `OB55 / 1.134.21` and the `loginbp`
  host dynamically; `br_engine` still sends `1.132.21` as its login version
  (accepted by production — version alone does not gate acceptance).
