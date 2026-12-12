"""LOGIN-GUARD: MajorLogin must not fire while pre-login NLE upload fails.

Ban evidence (report): all6 "protection bypass" bans occurred at a full
MajorLogin whose pre-login EventLogger upload had failed; cached-token
logins never banned. This test proves the gate: NLE failure -> no
MajorLogin call; NLE success -> MajorLogin proceeds.
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import br_engine as b  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


class _ReachedMajorLogin(Exception):
    """Sentinel: the flow reached send_majorlogin (success path)."""


def _run(nle_result, force_env=None):
    calls = {"majorlogin": 0}

    async def _vc(region):
        return ("rel-1", "cv-1", "https://client.us.freefiremobile.com", "gv", "1.132.21")

    async def _tok(uid, password):
        return ("oid-1", "at-1", "pf-1")

    async def _payload(at, oid, pf, cv, lang_code=None, region=None, uid_hint=None):
        return ({"x": 1}, {"y": 1})

    async def _nle(uid, su, at, region="", force=False, **kw):
        return nle_result

    async def _major(p, rel, su, uid=None):
        calls["majorlogin"] += 1
        return None   # code path: mresp is None -> return None (stops the flow)

    saved = {k: getattr(b, k) for k in (
        "version_config", "get_access_token", "get_payload",
        "network_log_event", "send_majorlogin", "get_device_for_account")}
    old_env = os.environ.get("HAZU_FORCE_LOGIN")
    old_err = b.LAST_LOGIN_ERROR
    b.version_config = _vc
    b.get_access_token = _tok
    b.get_payload = _payload
    b.network_log_event = _nle
    b.send_majorlogin = _major
    b.get_device_for_account = lambda uid: {}
    if force_env is None:
        os.environ.pop("HAZU_FORCE_LOGIN", None)
    else:
        os.environ["HAZU_FORCE_LOGIN"] = force_env
    try:
        res = asyncio.run(b.process_account_uid_pass(
            "guardtestuid", "pw", region_hint="NA", force_fresh=True))
        return res, calls["majorlogin"], b.LAST_LOGIN_ERROR
    finally:
        for k, v in saved.items():
            setattr(b, k, v)
        if old_env is None:
            os.environ.pop("HAZU_FORCE_LOGIN", None)
        else:
            os.environ["HAZU_FORCE_LOGIN"] = old_env
        b.LAST_LOGIN_ERROR = old_err


def test_nle_failure_blocks_majorlogin():
    res, ml_calls, err = _run(nle_result=False)
    check("returns None on NLE failure", res is None)
    check("MajorLogin NEVER called", ml_calls == 0)
    check("LAST_LOGIN_ERROR mentions NLE", "NLE" in (err or ""))


def test_nle_success_allows_majorlogin():
    res, ml_calls, _ = _run(nle_result=True)
    check("MajorLogin called when NLE ok", ml_calls == 1)


def test_breakglass_override():
    res, ml_calls, _ = _run(nle_result=False, force_env="1")
    check("HAZU_FORCE_LOGIN=1 forces MajorLogin despite NLE failure",
          ml_calls == 1)


if __name__ == "__main__":
    test_nle_failure_blocks_majorlogin()
    test_nle_success_allows_majorlogin()
    test_breakglass_override()
    print(f"\nRESULT: {PASS}/{PASS + FAIL} checks passed"
          + ("   ✅ ALL GREEN" if FAIL == 0 else f"   ❌ {FAIL} FAILED"))
    sys.exit(1 if FAIL else 0)
