"""Run offline with synthetic round records."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"runner"))
import desk_ship_remote as remote


class Rounds(unittest.TestCase):
    def test_timed_out_findings_match_the_exact_commit(self):
        with tempfile.TemporaryDirectory() as root, patch.object(remote,"repo",Path(root).resolve(),create=True):
            key="2026-12-16-deadbeef01"
            folder=Path(root)/".engine/sweep"/key
            folder.mkdir(parents=True)
            head="a"*40
            step=dict(spell="sweep",subtype="timeout",sweep_run=key,report=dict(head=head))
            finding=dict(title="Missing record",severity="blocking",invariant="save-once")
            (folder/"bugs.json").write_text(json.dumps([finding]))
            self.assertEqual(remote.round_evidence(step),{})
            (folder/"triage.json").write_text(json.dumps(dict(head=head,items=[dict(category="suggestion",title="New color")])))
            result=remote.round_evidence(step)["roundFindings"]
            self.assertEqual([x["level"] for x in result],["blocking","blue"])
            self.assertEqual(result[0]["invariant"],"save-once")
            self.assertEqual(remote.round_evidence(dict(step,sweep_run="../"+key)),{})
            for mismatch in [dict(head="b"*40),dict(head=head,open_bugs=0)]:
                self.assertEqual(remote.round_evidence(dict(step,report=mismatch)),{})
            (folder/"bugs.json").write_text("{")
            self.assertEqual(remote.round_evidence(step),{})

    def test_review_without_grades_is_unknown(self):
        report=dict(head="a"*40,verdict="changes")
        self.assertEqual(remote.round_evidence(dict(spell="review",report=report)),{})
        report["findings"]=[dict(title="Missing label",priority="yellow",evidence="Check button")]
        row=remote.round_evidence(dict(spell="review",report=report))["roundFindings"][0]
        self.assertEqual((row["level"],row["evidence"]),("yellow","Check button"))
        self.assertEqual(remote.round_evidence(dict(spell="ship",report=report)),{})
