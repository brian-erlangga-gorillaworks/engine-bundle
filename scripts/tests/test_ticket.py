import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import gwstack_ticket as gate


class TicketTest(unittest.TestCase):
    def setUp(self):
        self.ticket = json.loads((ROOT / "templates/engine/ticket.example.json").read_text())
        self.owner = dict(human_verified=True, approval_ref="review 1", assignee="a",
                          digest=gate.digest(self.ticket))
        self.live = dict(complete=True, read_at=100, ticket=copy.deepcopy(self.ticket),
                         state="Todo", labels=["agent-ready"], assignee="a",
                         blocked_by={"DEMO-2": "completed"}, access=True, conflict_free=True,
                         repo_adopted=True, review_capacity=True)

    def test_proposal_never_grants_readiness(self):
        self.assertEqual(gate.propose(self.ticket)["action"], "propose_only")
        for field in self.ticket:
            ticket = self.ticket.copy()
            del ticket[field]
            self.assertEqual(gate.propose(ticket)["action"], "hold", field)
        for field in gate.RISKS:
            for value, action in [(True, "local"), (None, "hold"), ("no", "hold")]:
                ticket = copy.deepcopy(self.ticket)
                ticket["risks"][field]["yes"] = value
                self.assertEqual(gate.propose(ticket)["action"], action)
        for patch in (dict(decisions=["which reader?"]), dict(acceptance=[{"criterion": "AC4"}]),
                      dict(dependencies=["DEMO-1"]), dict(context_approved=False)):
            self.assertEqual(gate.propose(dict(self.ticket, **patch))["action"], "hold")

    def pickup(self, **updates):
        return gate.pickup(self.ticket, self.owner, lambda _: dict(self.live, **updates), now=lambda: 102)

    def test_recheck_each_time(self):
        reader = Mock(side_effect=[self.live, dict(self.live, labels=[])])
        for action in ("eligible_one", "hold"):
            result = gate.pickup(self.ticket, self.owner, reader, now=lambda: 102)
            self.assertEqual(result["action"], action)
        self.assertEqual(reader.call_count, 2)
        reader.assert_called_with(self.ticket["issue"])
        for field in self.live:
            self.assertEqual(self.pickup(**{field: None})["action"], "hold", field)
        for patch in (dict(state="In Progress"), dict(assignee="b"), dict(read_at=40),
                      dict(blocked_by={}), dict(blocked_by={"DEMO-2": "canceled"}),
                      dict(labels=["agent-ready", "AGENT-BLOCKED"]), dict(labels=["agent-ready", "gw:ship"])):
            self.assertEqual(self.pickup(**patch)["action"], "hold", patch)

    def test_human_and_approved_context_required(self):
        for field in ("team", "project", "issue", "goal", "context", "risks", "decisions", "touches"):
            self.assertEqual(self.pickup(ticket=dict(self.ticket, **{field: "changed"}))["action"], "hold")
        for field in self.owner:
            with self.subTest(field=field):
                value = self.owner[field]
                self.owner[field] = None
                self.assertEqual(self.pickup()["action"], "hold")
                self.owner[field] = value
