#!/usr/bin/env python3
"""Data-upload channel (NetworkLogEvent) — the missing presence signal
behind the2026 'Disabling data upload' bans.

Offline: stubs br_engine.client, asserts URL/headers/body/throttle/
error-tolerance and the login/worker wiring. No network.
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import br_engine  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[PASS] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name} {detail}")


class _Resp:
    def __init__(self, code=200):
        self.status_code = code


class _StubClient:
    def __init__(self, code=200, raise_exc=None):
        self.calls = []
        self.code = code
        self.raise_exc = raise_exc

    async def post(self, url, headers=None, data=None):
        self.calls.append({"url": url, "headers": dict(headers or {}),
                           "data": data})
        if self.raise_exc:
            raise self.raise_exc
        return _Resp(self.code)


def _run(coro):
    return asyncio.run(coro)


def t_send_and_throttle():
    old_client = br_engine.client
    old_last = dict(br_engine._NLE_LAST)
    old_logged = set(br_engine._NLE_LOGGED)
    stub = _StubClient(code=200)
    br_engine.client = stub
    br_engine._NLE_LAST.clear()
    br_engine._NLE_LOGGED.clear()
    try:
        ok = _run(br_engine.network_log_event(
            "8557910196", "https://clientbp.ggblueshark.com/", "JWT.TOK"))
        check("first call sent + HTTP200 -> True", ok is True)
        check("exactly one POST", len(stub.calls) == 1, len(stub.calls))
        c = stub.calls[0]
        check("URL is cluster /NetworkLogEvent",
              c["url"] == "https://clientbp.ggblueshark.com/NetworkLogEvent",
              c["url"])
        check("Bearer JWT header", c["headers"].get("Authorization")
              == "Bearer JWT.TOK", c["headers"].get("Authorization"))
        check("octet-stream body present",
              c["headers"].get("Content-Type") == "application/octet-stream"
              and c["data"] == b"", (c["headers"].get("Content-Type"),
                                     c["data"]))
        # second call inside the60s window is throttled
        ok2 = _run(br_engine.network_log_event(
            "8557910196", "https://clientbp.ggblueshark.com/", "JWT.TOK"))
        check("throttled inside window", ok2 is False
              and len(stub.calls) == 1, len(stub.calls))
        # force bypasses the throttle
        ok3 = _run(br_engine.network_log_event(
            "8557910196", "https://clientbp.ggblueshark.com/", "JWT.TOK",
            force=True))
        check("force bypasses throttle", ok3 is True
              and len(stub.calls) == 2, len(stub.calls))
        # missing args -> no request
        _run(br_engine.network_log_event("8557910196", "", "JWT.TOK"))
        _run(br_engine.network_log_event("8557910196",
                                         "https://x/", ""))
        check("missing server_url/jwt -> no request",
              len(stub.calls) == 2, len(stub.calls))
    finally:
        br_engine.client = old_client
        br_engine._NLE_LAST.clear()
        br_engine._NLE_LAST.update(old_last)
        br_engine._NLE_LOGGED.clear()
        br_engine._NLE_LOGGED.update(old_logged)


def t_error_tolerance():
    old_client = br_engine.client
    old_last = dict(br_engine._NLE_LAST)
    old_logged = set(br_engine._NLE_LOGGED)
    try:
        stub = _StubClient(code=500)
        br_engine.client = stub
        br_engine._NLE_LAST.clear()
        br_engine._NLE_LOGGED.clear()
        ok = _run(br_engine.network_log_event(
            "u1", "https://h/", "j", force=True))
        check("HTTP500 tolerated (returns False, no raise)", ok is False)

        stub2 = _StubClient(raise_exc=RuntimeError("boom"))
        br_engine.client = stub2
        br_engine._NLE_LAST.clear()
        ok2 = _run(br_engine.network_log_event(
            "u2", "https://h/", "j", force=True))
        check("network exception tolerated (returns False, no raise)",
              ok2 is False)
    finally:
        br_engine.client = old_client
        br_engine._NLE_LAST.clear()
        br_engine._NLE_LAST.update(old_last)
        br_engine._NLE_LOGGED.clear()
        br_engine._NLE_LOGGED.update(old_logged)


def t_wiring():
    src_path = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "br_engine.py")
    with open(src_path, "r", encoding="utf-8") as f:
        src = f.read()
    check("login path registers live session",
          "_LIVE_SESSIONS[str(uid)] = {" in src)
    check("login path fires an immediate NetworkLogEvent",
          "network_log_event(\n                uid, eff_srv_url, "
          "mresp.token, force=True)" in src
          or "network_log_event(uid, eff_srv_url, mresp.token, force=True)"
          in src)
    check("worker iterates live sessions",
          "async def network_log_worker" in src
          and "for uid, s in list(_LIVE_SESSIONS.items())" in src)
    app_path = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "app.py")
    with open(app_path, "r", encoding="utf-8") as f:
        app_src = f.read()
    check("app main starts the network-log worker",
          "asyncio.create_task(br_engine.network_log_worker())" in app_src)


if __name__ == "__main__":
    t_send_and_throttle()
    t_error_tolerance()
    t_wiring()
    print(f"\nRESULT: {PASS}/{PASS + FAIL} checks passed"
          + ("   ✅ ALL GREEN" if FAIL == 0 else f"   ❌ {FAIL} FAILED"))
    sys.exit(1 if FAIL else 0)
