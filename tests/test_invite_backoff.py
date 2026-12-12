"""Invite-round backoff regression (source markers)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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


src = open(os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "br_engine.py"), encoding="utf-8").read()

check("backoff wait computed", "_iv_wait = TEAM_INVITE_CYCLE_WAIT if cycle <= 20 else 2.0" in src)
check("backoff used in wait", "timeout=_iv_wait" in src)
check("invite send site intact", "invite_player_in_team(tuid, current_key, current_iv, region=account_region)" in src)
check("team size gate intact", "if cnt >= TEAM_SIZE:" in src)

print(f"\nRESULT: {PASS}/{PASS + FAIL} checks passed"
      + ("   ✅ ALL GREEN" if FAIL == 0 else f"   ❌ {FAIL} FAILED"))
sys.exit(1 if FAIL else 0)
