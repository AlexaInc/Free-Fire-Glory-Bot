#!/usr/bin/env python3
"""E2E test-flow orchestrator unit tests (offline, no network, no launch).

Covers:
  1. checker-response classification (FREE / BANNED / ERROR / garbage)
  2. squad selection: only checker-FREE accounts of the mode's region,
     exactly 4, loud failure on shortfall (never launches short)
  3. team dict assembly: schema keys, ban-note stripping, mode/region/env
  4. standing-order gate: account creation is OFF in code
  5. stage list covers the full user-specified pipeline
"""
import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import test_flow  # noqa: E402


def _rec(uid, region="NA", **kw):
    r = {"uid": uid, "password": "x", "account_id": uid, "name": f"n{uid}",
         "region": region, "player_env": "mobile", "jwt_token": "j",
         "server_url": "https://u", "level": 2, "exp": 48}
    r.update(kw)
    return r


class ClassifyTests(unittest.TestCase):
    def test_free(self):
        v, per, _ = test_flow.classify_check_response(
            {"status": "success", "data": {"is_banned": 0, "period": 0}})
        self.assertEqual((v, per), ("FREE", 0))

    def test_banned(self):
        v, per, _ = test_flow.classify_check_response(
            {"status": "success", "data": {"is_banned": 1, "period": 1}})
        self.assertEqual((v, per), ("BANNED", 1))

    def test_api_error(self):
        v, _, msg = test_flow.classify_check_response(
            {"status": "error", "msg": "T_P_WRONG_ACCOUNT"})
        self.assertEqual(v, "ERROR")
        self.assertIn("T_P_WRONG_ACCOUNT", msg)

    def test_garbage(self):
        self.assertEqual(test_flow.classify_check_response(None)[0], "ERROR")
        self.assertEqual(test_flow.classify_check_response([1, 2])[0], "ERROR")
        self.assertEqual(
            test_flow.classify_check_response({"status": "success",
                                               "data": {}})[0], "ERROR")


class SelectSquadTests(unittest.TestCase):
    def _pool(self):
        na = [_rec(f"na{i}") for i in range(6)]
        bd = [_rec(f"bd{i}", region="BD") for i in range(6)]
        return na + bd

    def test_picks_four_free_of_region(self):
        pool = self._pool()
        checker = {r["uid"]: "FREE" for r in pool}
        checker["na0"] = "BANNED"
        checker["na1"] = "ERROR:x"
        picked = test_flow.select_squad("CS_RANKED", checker, pool)
        self.assertEqual(len(picked), 4)
        self.assertEqual([p["uid"] for p in picked],
                         ["na2", "na3", "na4", "na5"])
        self.assertTrue(all(p["region"] == "NA" for p in picked))

    def test_br_uses_bd_region(self):
        pool = self._pool()
        checker = {r["uid"]: "FREE" for r in pool}
        picked = test_flow.select_squad("BR_RANKED", checker, pool)
        self.assertEqual([p["uid"] for p in picked],
                         ["bd0", "bd1", "bd2", "bd3"])

    def test_shortfall_raises_never_partial(self):
        pool = [_rec("only1")] + [_rec(f"bd{i}", region="BD") for i in range(5)]
        checker = {r["uid"]: "FREE" for r in pool}
        with self.assertRaises(RuntimeError):
            test_flow.select_squad("CS_RANKED", checker, pool)

    def test_all_banned_raises(self):
        pool = self._pool()
        checker = {r["uid"]: "BANNED" for r in pool}
        with self.assertRaises(RuntimeError):
            test_flow.select_squad("CS_RANKED", checker, pool)

    def test_unknown_mode_raises(self):
        with self.assertRaises(ValueError):
            test_flow.select_squad("SOLO", {}, self._pool())


class BuildTeamTests(unittest.TestCase):
    def test_schema_and_ban_strip(self):
        sel = [_rec("a1", banned=True, banned_at="x",
                   ban_reason="protection bypass", ban_source="majorlogin"),
               _rec("a2"), _rec("a3"), _rec("a4")]
        t = test_flow.build_team_dict("CS_RANKED", sel, "9001")
        self.assertEqual(t["mode"], "CS_RANKED")
        self.assertEqual(t["region"], "NA")
        self.assertEqual(t["clan_id"], "9001")
        self.assertEqual(t["env"], "mobile")
        self.assertEqual(len(t["accounts"]), 4)
        for a in t["accounts"]:
            for k in a:
                self.assertFalse(str(k).startswith("ban_"), k)
        self.assertIn("created_at", t)
        self.assertIn("mode_updated_at", t)
        self.assertEqual(t["accounts"][0]["uid"], "a1")


class StandingOrderTests(unittest.TestCase):
    def test_account_creation_is_off(self):
        self.assertFalse(test_flow.CREATE_ACCOUNTS_ALLOWED)
        self.assertIn("standing order", test_flow.CREATE_SKIP_REASON)

    def test_stages_cover_full_user_pipeline(self):
        required = ["preflight_ban_check", "create_accounts", "launch_login",
                    "join_guild", "team_up", "equip_homer", "matchmaking",
                    "match_spawn", "match_control", "match_end_loop"]
        self.assertEqual(test_flow.STAGES, required)

    def test_runner_starts_idle(self):
        r = test_flow.FlowRunner()
        st = r.state()
        self.assertFalse(st["running"])
        self.assertFalse(st["finished"])
        self.assertEqual(st["passes"], 0)
        self.assertEqual(len(st["steps"]), len(test_flow.STAGES))


class _FakeBotState:
    def __init__(self):
        self.logs = []
        self.accounts = {}

    def log(self, msg, level="info"):
        self.logs.append({"t": 0, "time": "", "message": msg, "level": level})


class BanFastFailTests(unittest.TestCase):
    """[BANNED] log markers must fail a stage fast (no180s timeout)."""

    def _runner(self):
        r = test_flow.FlowRunner()
        r.bot_state = _FakeBotState()
        r.squad_uids = ["8563628442", "8563628723"]
        return r

    def test_fail_on_ban_marks_stage(self):
        r = self._runner()
        cur = r._log_cursor()
        r.bot_state.logs.append(
            {"t": 0, "time": "", "level": "error",
             "message": "[BANNED] Account 8563628442 banned (server "
                        "verdict) — stopping worker"})
        self.assertTrue(r._fail_on_ban("launch_login", cur))
        st = r.steps["launch_login"]
        self.assertEqual(st.status, "fail")
        self.assertIn("Protection-Bypass", st.detail)
        self.assertIn("no retry", st.detail)
        self.assertEqual(r._last_error, "server ban at launch_login")

    def test_fail_on_ban_silent_without_markers(self):
        r = self._runner()
        cur = r._log_cursor()
        r.bot_state.logs.append(
            {"t": 0, "time": "", "level": "info",
             "message": "[LOGIN] UID8563628442..."})
        self.assertFalse(r._fail_on_ban("launch_login", cur))
        self.assertEqual(r.steps["launch_login"].status, "pending")

    def test_stage_wait_returns_ban_on_marker(self):
        r = self._runner()

        async def run():
            cur = r._log_cursor()
            # marker appears immediately; predicate would never be true
            r.bot_state.logs.append(
                {"t": 0, "time": "", "level": "error",
                 "message": "[BANNED] Account 8563628723 banned (server "
                            "verdict) — stopping worker"})
            return await r._stage_wait(
                "launch_login", lambda nl, st: False, timeout=0.5,
                cursor=cur)

        res = asyncio.run(run())
        self.assertEqual(res, "ban")
        self.assertEqual(r.steps["launch_login"].status, "fail")


if __name__ == "__main__":
    unittest.main(verbosity=2)
