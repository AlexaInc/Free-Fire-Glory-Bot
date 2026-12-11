#!/usr/bin/env python3
"""
Diagnostic: find which MajorLogin device-field group triggers
BR_AUTH_ABNORMAL_GAME_CLIENT (HTTP 400) on the original server.

Creates one FRESH guest account per variant (register -> token grant ->
MajorRegister -> MajorLogin), so no account's state contaminates another.
No account is kept; we only record whether MajorLogin was accepted.

Run:  python3 tools/diag_majorlogin_fields.py [region]   (default BD)
"""
import sys
import pathlib
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import guest_generator as G   # noqa: E402


def build(profile_overrides: dict) -> dict:
    """Mobile baseline + overrides -> device_profile dict for build_login_and_data_payloads."""
    prof = {
        "model": "Xiaomi POCO X3",
        "system_software": "Android OS 10 / API-29 (QQ3A.200805.001/135998ea76)",
        "gpu_renderer": "Adreno (TM) 618",
        "gpu_version": "OpenGL ES 3.2 V@415.0 (GIT@29668c6, I386ada412e, 1599643163) (Date:09/09/20)",
    }
    prof.update(profile_overrides)
    return prof


EMU = dict(G.EMULATOR_PROFILE)


def attempt(region: str, label: str, device_profile: dict) -> str:
    api = G.GarenaClient()
    release_v, game_version, login_url, gop_url, app_version = G.fetch_version_config(region, api.session)
    lang = G.Config.REGION_LANG.get(region.upper(), "en")
    password = G.generate_password()
    uid = api.register_account(password, gop_url, app_version)
    if not uid:
        return f"register-failed ({api.last_error})"
    tok = api.grant_token(uid, password, gop_url, app_version)
    if not tok:
        return f"grant-failed ({api.last_error})"
    open_id, access_token = tok["open_id"], tok["access_token"]
    platform = tok.get("platform", 4)
    import random, uuid
    client_ip = random.choice(G.REGIONAL_IPS.get(region.upper(), G.REGIONAL_IPS["BD"]))
    device_id = f"Google|{uuid.uuid4()}"
    nick = G.generate_random_name("DG")
    if not api.major_register(release_v, access_token, open_id, nick, game_version, login_url, lang):
        return f"majorregister-failed ({api.last_error})"
    mp, _lp = G.build_login_and_data_payloads(
        access_token, open_id, platform, game_version, lang, region, client_ip,
        device_id=device_id, device_profile=device_profile)
    res = api.major_login(mp, login_url, release_v)
    if res and (("8" in res) or (8 in res)):
        return "ACCEPTED"
    return f"REJECTED ({api.last_error or 'no jwt'})"


def main():
    region = sys.argv[1] if len(sys.argv) > 1 else "BD"
    variants = [
        ("V0 mobile baseline", build({})),
        ("V1 + OS/screen/RAM", build({
            "system_software": EMU["system_software"], "screen_width": 2400,
            "screen_height": 1080, "screen_dpi": "400", "memory": 8192})),
        ("V2 + AMD CPU", build({
            "system_software": EMU["system_software"], "screen_width": 2400,
            "screen_height": 1080, "screen_dpi": "400", "memory": 8192,
            "processor_details": EMU["processor_details"]})),
        ("V3 + emulator GPU", build({
            "system_software": EMU["system_software"], "screen_width": 2400,
            "screen_height": 1080, "screen_dpi": "400", "memory": 8192,
            "processor_details": EMU["processor_details"],
            "gpu_renderer": EMU["gpu_renderer"], "gpu_version": EMU["gpu_version"]})),
        ("V4 + AVD model", build(dict(EMU))),
        # V4 == full EMULATOR_PROFILE; build_login_and_data_payloads then also
        # applies the non-ARM64 arch rule (73/74/79/81) because the profile
        # carries processor_details.
    ]
    print(f"region={region}  ({time.strftime('%H:%M:%S')})")
    results = {}
    for label, prof in variants:
        r = attempt(region, label, prof)
        results[label] = r
        print(f"  {label:26s} -> {r}")
        time.sleep(2.0)
    print("\nSUMMARY")
    for k, v in results.items():
        print(f"  {k:26s} {v}")


if __name__ == "__main__":
    main()
