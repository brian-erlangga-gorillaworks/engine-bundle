"""Accounting and go/no-go controls for a future comparison."""
from datetime import datetime, timezone
from unittest import TestCase, main
from scorecard import measure, publication_gaps


class Scorecard(TestCase):
    def test_one_unit_several_issues_is_not_a_publication_receipt(self):
        row = dict(ticket="T1", head="b", base="a", verdict="clean")
        rows = [row, dict(row)]
        assignments = dict(T1=["DEMO-1", "DEMO-2"])
        d = dict(tracker=dict(assignments=assignments), ticketRounds=rows)
        self.assertIn("T1", publication_gaps(d))
        d["tracker"]["assignments"] = {"DEMO-1": ["DEMO-1"]}
        for review in rows:
            review["ticket"] = "DEMO-1"
        self.assertEqual(publication_gaps(d), {})
        rows[1]["base"] = "c"
        self.assertIn("DEMO-1", publication_gaps(d))

    def test_accounting_does_not_count_cache_or_concurrency_twice(self):
        start = datetime.fromtimestamp(0, timezone.utc)
        row = dict(seconds=8, tokens_cache_read=12, tokens_in=16, tokens_out=3,
                   launched=True, spell="ship", ticket="D", model="mock", effort="high",
                   at="1970-01-01T00:00:09Z", head="h", report=dict(head="h"))
        sessions = [row, dict(row, at="1970-01-01T00:00:11Z")]
        worker = dict(marker=dict(run="r"), worker=dict(head="h"), sessions=sessions)
        desk = dict(head="h", engine="a", starter="s", ledger=[dict(x) for x in sessions],
                    receipts=[dict(run="r", sessions=2, head="h", state="qa-ready", at=13)],
                    tracker=dict(run="r", assignments={}), ticketRounds=[])
        result = measure(worker, desk, start)
        self.assertEqual(result["total"]["tokens"], 38)
        self.assertEqual(result["total"]["fresh_input"], 8)
        self.assertEqual(result["overlapping_seconds"], 6)
        self.assertEqual(result["between_calls_seconds"], 3)
        desk["ledger"][1]["head"] = "other"
        with self.assertRaises(ValueError):
            measure(worker, desk, start)


if __name__ == "__main__":
    main()
