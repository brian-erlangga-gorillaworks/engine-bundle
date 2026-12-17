"""Offline watch ticks. A failed Linear write must never buy another session."""
import asyncio
import os
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import gwstack_runner as r  # noqa: E402

STEP = {"spell": "ship", "ok": True, "subtype": "success", "cost_usd": 1, "seconds": 1, "turns": 1}
PIN = {"branch": "feature/search", "head": "a" * 40}
CLEAN = {**STEP, "spell": "review", "report": {
    **PIN, "verdict": "clean", "outcome": "done", "golden": {"pass": 1, "total": 1},
    "verification": {**PIN, "inputs": "b" * 64, "cases": 1,
                     "checks": [{"id": "e2e", "exit": 0}, {"id": "checks.1", "exit": 0}]}}}
UPDATED = {"issueUpdate": {"success": True}}


def page(*labels, feedback=(), cursor=None):
    def label(name):
        return {"id": "id-" + name, "name": name}

    issue = {"id": "1", "identifier": "DEMO-1", "title": "Search", "url": "https://example.org/1",
             "labels": {"nodes": [label(s) for s in labels], "pageInfo": {"hasNextPage": False}}}
    return {"commands": {"nodes": [issue] if labels else []},
            "issueLabels": {"nodes": [label("gw:done"), label("gw:failed")]},
            "feedback": {"nodes": [{"id": uid, "identifier": "DEMO-" + uid, "labels": {"nodes": [label("bug")],
                              "pageInfo": {"hasNextPage": False}}} for uid in feedback],
                         "pageInfo": {"hasNextPage": bool(cursor), "endCursor": cursor}}}


class WatchTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = r.load_config(os.devnull)
        self.cfg["repo"] = self.cfg["state_dir"] = tmp.name
        self.cfg["linear"].update(team="GW", project="Search", api_key_env="TEST_KEY")
        for name in ("linear_api", "loop", "run_once", "post_linear"):
            mock = patch.object(r, name)
            self.addCleanup(mock.stop)
            setattr(self, name, mock.start())
        self.loop.return_value = [STEP, CLEAN]
        self.run_once.return_value = {**STEP, "spell": "spec"}

    async def test_one_scoped_poll_when_idle(self):
        self.linear_api.return_value = page()
        for field, project in [("name", "Search"), ("id", "86e84af7-b90e-4b5d-b5b8-0b1a3b5443d4")]:
            self.cfg["linear"]["project"] = project
            self.assertFalse(await r.watch_once(self.cfg))
            query, variables, key = self.linear_api.call_args.args
            self.assertEqual((query, key), (r.ISSUES_QUERY, "TEST_KEY"))
            for kind in ("commands", "feedback"):
                self.assertEqual(variables[kind]["team"], {"key": {"eq": "GW"}})
                self.assertEqual(variables[kind]["project"], {field: {"eq": project}})
        self.cfg["linear"].update(project="", retrigger_labels=[])
        self.assertFalse(await r.watch_once(self.cfg))
        variables = self.linear_api.call_args.args[1]
        self.assertNotIn("project", variables["commands"])
        self.assertFalse(variables["enabled"])
        self.assertEqual(self.linear_api.call_count, 3)
        self.loop.assert_not_awaited()
        self.run_once.assert_not_awaited()

    async def test_paused_or_capped_never_dispatches(self):
        with patch.object(r, "paused", return_value=True):
            self.assertFalse(await r.watch_once(self.cfg))
        r.add_spend(self.cfg, self.cfg["budget"]["daily_usd"] - 0.5)
        self.assertFalse(await r.watch_once(self.cfg))
        self.linear_api.assert_not_called()
        self.loop.assert_not_awaited()
        self.run_once.assert_not_awaited()

    async def test_no_done_label_for_a_clean_verdict_without_fresh_proof(self):
        for evidence in ({}, {**CLEAN["report"]["verification"], "head": "stale"}):
            self.loop.return_value = [{**CLEAN, "report": {**CLEAN["report"], "verification": evidence}}]
            self.linear_api.side_effect = [page("gw:ship"), UPDATED]
            self.assertTrue(await r.watch_once(self.cfg))
            self.assertEqual(self.linear_api.call_args.args[1]["input"]["addedLabelIds"], ["id-gw:failed"])

    async def test_ship_and_loop_use_review_outcome(self):
        for label, accepted in [("gw:ship", False), ("gw:loop", True)]:
            self.loop.return_value = [STEP, CLEAN] if accepted else [STEP]
            self.linear_api.side_effect = [page(label, "Other"), UPDATED]
            self.assertTrue(await r.watch_once(self.cfg))
            self.loop.assert_awaited_with(self.cfg, "DEMO-1 Search (https://example.org/1)")
            result = "gw:done" if accepted else "gw:failed"
            self.linear_api.assert_called_with(r.UPDATE_LABELS, {"id": "1", "input": {
                "removedLabelIds": ["id-" + label], "addedLabelIds": ["id-" + result]}}, "TEST_KEY")
        self.assertEqual(self.post_linear.call_count, 2)
        self.assertIn("$2.00", self.post_linear.call_args.args[1])
        self.run_once.assert_not_awaited()

    async def test_preflight_rejection_posts_reason_once(self):
        self.loop.return_value = [r.stopped("Checkout needs attention")]
        self.linear_api.side_effect = [page("gw:ship"), UPDATED]
        self.assertTrue(await r.watch_once(self.cfg))
        self.assertIn("Checkout needs attention", self.post_linear.call_args.args[1])
        self.assertEqual(self.linear_api.call_args.args[1]["input"]["addedLabelIds"], ["id-gw:failed"])

    async def test_one_ticket_is_never_a_feature_trigger(self):
        self.linear_api.return_value = page(feedback=["1"])
        self.assertFalse(await r.watch_once(self.cfg))
        self.assertFalse(self.linear_api.call_args.args[1]["enabled"])
        self.cfg["linear"]["allow_feedback_ship"] = True
        for label in ("agent-ready", "agent-blocked", "needs owner"):
            self.linear_api.return_value = page("gw:ship", label)
            self.assertFalse(await r.watch_once(self.cfg))
            item = page(feedback=["1"])
            item["feedback"]["nodes"][0]["labels"]["nodes"].append({"name": label})
            self.linear_api.return_value = item
            self.assertFalse(await r.watch_once(self.cfg))
        self.loop.assert_not_awaited()
        self.post_linear.assert_not_called()

    async def test_hold_does_not_starve_other_commands(self):
        first = page("gw:ship", "agent-blocked")
        first["commands"]["pageInfo"] = {"hasPreviousPage": True, "startCursor": "next"}
        second = page("gw:spec")
        second["commands"]["nodes"][0]["identifier"] = "DEMO-2"
        self.linear_api.side_effect = [first, second, UPDATED]
        self.assertTrue(await r.watch_once(self.cfg))
        self.assertEqual(self.linear_api.call_args_list[1].args[1]["before"], "next")
        self.loop.assert_not_awaited()
        self.assertTrue(self.run_once.await_args.args[2].startswith("DEMO-2 "))

    async def test_no_dispatch_keeps_command_and_feedback(self):
        self.cfg["linear"]["allow_feedback_ship"] = True
        self.linear_api.side_effect = [page("gw:spec"), page("gw:ship", "Bug"), page(feedback=["1"])]
        self.run_once.return_value = None
        self.loop.side_effect = [[], [], [STEP]]
        for _ in range(3):
            self.assertFalse(await r.watch_once(self.cfg))
        self.post_linear.assert_not_called()
        self.linear_api.side_effect = [page(feedback=["1"])]
        self.assertTrue(await r.watch_once(self.cfg))
        self.assertIn("DEMO-1", self.loop.await_args.args[1])

    async def test_feedback_batched_once_across_pages_and_explicit_requests(self):
        self.cfg["linear"]["allow_feedback_ship"] = True
        self.linear_api.side_effect = [
            page("gw:ship", "gw:loop", "Bug", "gw:failed"), UPDATED,
            page(feedback=["1", "2"], cursor="next"), page(feedback=["3"]),
            page(feedback=["1", "2", "3"]), page(feedback=["2", "4"])]
        self.assertTrue(await r.watch_once(self.cfg))
        removed = self.linear_api.call_args.args[1]["input"]["removedLabelIds"]
        self.assertCountEqual(removed, ["id-gw:ship", "id-gw:loop", "id-gw:failed"])
        self.assertTrue(await r.watch_once(self.cfg))
        self.assertEqual(self.linear_api.call_args.args[1]["after"], "next")
        self.assertTrue(self.loop.await_args.args[1].endswith("DEMO-2, DEMO-3"))
        self.assertFalse(await r.watch_once(self.cfg))
        self.assertTrue(await r.watch_once(self.cfg))
        self.assertTrue(self.loop.await_args.args[1].endswith("DEMO-4"))
        self.assertEqual(self.loop.await_count, 3)

    async def test_retry_only_pending_writes_even_at_cap(self):
        self.linear_api.side_effect = [page("gw:spec"), {"issueUpdate": {"success": False}}, UPDATED]
        self.post_linear.side_effect = [TimeoutError(), None]
        with self.assertRaises(TimeoutError):
            await r.watch_once(self.cfg)
        with patch.dict(self.cfg["linear"], project="Different"), self.assertRaisesRegex(RuntimeError, "project"):
            await r.watch_once(self.cfg)
        r.add_spend(self.cfg, self.cfg["budget"]["daily_usd"])
        with self.assertRaisesRegex(RuntimeError, "label update"):
            await r.watch_once(self.cfg)
        self.assertTrue(await r.watch_once(self.cfg))
        self.assertFalse(await r.watch_once(self.cfg))
        self.run_once.assert_awaited_once_with(self.cfg, "spec", "DEMO-1 Search (https://example.org/1)")
        self.loop.assert_not_awaited()
        self.assertEqual(self.post_linear.call_count, 2)
        self.assertEqual(self.linear_api.call_args_list[-1], self.linear_api.call_args_list[-2])

    async def test_busy_or_failed_poll_sleeps_before_retry(self):
        self.linear_api.side_effect = TimeoutError("offline")
        with (patch.object(r, "project_lock", side_effect=[BlockingIOError(), nullcontext()]),
              patch.object(asyncio, "sleep", side_effect=[None, asyncio.CancelledError()]) as sleep,
              patch.object(sys, "stderr"), self.assertRaises(asyncio.CancelledError)):
            await r.watch(self.cfg)
        self.assertEqual(sleep.await_count, 2)
        self.assertEqual(self.linear_api.call_count, 1)
        self.loop.assert_not_awaited()
        self.run_once.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
