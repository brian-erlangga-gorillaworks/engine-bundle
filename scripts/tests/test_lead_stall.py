"""A lead left waiting on builders that died is ended and restarted from the queue, never left idle."""
import asyncio
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "runner"), str(ROOT / "scripts")]
import gwstack_runner as runner  # noqa: E402
import gwstack_ship as ship  # noqa: E402


class ResultMessage(SimpleNamespace):
    pass


class LeadStallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "claude"
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        env = patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.home)})
        env.start()
        self.addCleanup(env.stop)

    def transcript(self, name, age):
        path = self.home / "projects" / "-repo" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n")
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))

    def test_a_builder_still_writing_keeps_the_lead_alive(self):
        quiet = time.monotonic() - 700
        self.assertFalse(runner.lead_stalled("s1", time.monotonic(), 600))   # the lead itself just spoke
        self.transcript("s1.jsonl", 900)
        self.transcript("s1/subagents/agent-a.jsonl", 30)
        self.assertFalse(runner.lead_stalled("s1", quiet, 600))
        self.transcript("s1/subagents/agent-a.jsonl", 700)
        self.assertTrue(runner.lead_stalled("s1", quiet, 600))

    def test_a_silent_ship_session_ends_as_progress_and_is_not_billed(self):
        closed = []

        async def query(*, prompt, options):
            try:
                yield SimpleNamespace(subtype="init", data={"session_id": "s9"})
                await asyncio.sleep(3600)   # waiting for a notice from builders that died
            finally:
                closed.append(True)

        sdk = SimpleNamespace(ClaudeAgentOptions=lambda **kw: kw, ResultMessage=ResultMessage, query=query,
                              HookMatcher=lambda **kw: kw)
        cfg = {"repo": str(self.repo), "protected_branches": ["main"], "base_branch": "main", "engine": str(ROOT),
               "linear": {"api_key_env": "NO_SUCH_KEY"}, "budget": {"max_turns": 5, "run_usd": 1},
               "lead_stall_seconds": 0.2}
        with patch.dict(sys.modules, claude_agent_sdk=sdk), patch.object(runner.prgate, "settings", return_value=None):
            step = asyncio.run(asyncio.wait_for(runner._session(cfg, "ship", "once go", None), 10))
        self.assertEqual((step["ok"], step["subtype"], step["cost_unknown"]), (True, "stalled", False))
        self.assertEqual(closed, [True])
        self.assertEqual(ship.result(step, "ship", "b", "h")["outcome"], "progress")


if __name__ == "__main__":
    unittest.main()
