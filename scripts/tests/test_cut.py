"""The same planning entrypoint used by /ticket. No model, tracker or worker calls."""
from pathlib import Path
import json
import random
from itertools import permutations
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evals/checks"))
from ticket_parallel import cut, evidence, scenarios


def best(data):
    out = cut.propose(data)
    return out["candidates"][out["selected"]]


class CutTests(unittest.TestCase):
    def test_bundle_respects_local_access_boundaries(self):
        data = evidence("export.js", "view.js")
        for part in data["parts"]:
            part.update(route="web", outcome="Export", bundle="together")
        data["slots"] = 1
        self.assertEqual([t["route"] for t in best(data)["tickets"]], ["web"])
        data["parts"][1]["route"] = "other"
        self.assertEqual(len(best(data)["tickets"]), 2)
        self.assertTrue(cut.propose(data)["rejected"])

    def test_skill_routes_to_actual_command(self):
        for source in ["skills/ticket/SKILL.md", "skills/gwstack-plan/SKILL.md"]:
            self.assertIn("scripts/gwstack_cut.py", (ROOT/source).read_text(encoding="utf8"))
        for _, data in scenarios():
            result = subprocess.run([sys.executable, "-B", str(ROOT/"scripts/gwstack_cut.py")],
                                    input=json.dumps(data), capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(result.stdout), cut.propose(data))

    def test_effective_width_and_cost(self):
        for (name, data), expected in zip(scenarios(), (3, 1, 2, 1, 1, 1), strict=True):
            with self.subTest(name=name):
                out = cut.propose(data)
                self.assertEqual(out["action"], "proposal_only")
                selected = best(data)
                self.assertEqual(selected["peak"], expected)
                self.assertLessEqual(selected["elapsed"], out["candidates"][0]["elapsed"])
                self.assertEqual(set(out["final_jobs"]), data["jobs"].keys())
                self.assertCountEqual([k for t in selected["tickets"] for k in t["sources"]],
                                      [p["id"] for p in data["parts"]])
                for t in selected["tickets"]:
                    self.assertEqual(set(t["checks"]), {check for p in data["parts"]
                        if p["id"] in t["sources"] for check in p["checks"]})
                for plan in out["candidates"]:
                    times = {t["id"]: t["integrated"] for t in plan["tickets"]}
                    for t in plan["tickets"]:
                        for k in t["requires"].keys() | t["serialize_after"].keys():
                            self.assertLessEqual(times[k], t["start"])

    def test_milestone_zero_and_refill_without_batch_barrier(self):
        data = evidence("boot", "slow", "short", "consumer")
        for p in data["parts"][1:]:
            p.update(milestone=1)
        data["parts"][1]["effort"] = 24
        data["parts"][3]["needs"] = {"T3": "Ready interface"}
        rows = {p["id"]: p for p in best(data)["tickets"]}
        self.assertEqual(rows["T1"]["integrated"], rows["T2"]["start"])
        self.assertEqual(rows["T3"]["integrated"], rows["T4"]["start"])
        self.assertLess(rows["T4"]["start"], rows["T2"]["integrated"])

    def test_stable_reads_and_mutable_boundary(self):
        data = evidence("src/a", "src/c")
        for p in data["parts"]:
            p["reads"] = ["pinned.json"]
        self.assertEqual(best(data)["peak"], 2)
        data["parts"][1]["reads"].append("SRC\\A")
        self.assertEqual(best(data)["peak"], 1)
        parsed = cut.gwstack.plan_tickets(cut.propose(data)["draft"], strict=True)
        self.assertEqual(parsed[1]["blocked_by"], ["T1"])

    def test_alias_commands_folders_and_negative_controls(self):
        for a, b in [("web", "WEB/style.css"), ("src/A.py", "src/a.py")]:
            self.assertEqual(best(evidence(a, b))["peak"], 1)
        d = evidence("web/a", "web/b")
        d["jobs"]["check.1.broken"] = d["jobs"]["check.2"]
        self.assertEqual(best(d)["peak"], 1)
        d["jobs"]["check.1"] = d["jobs"].pop("check.1.broken")
        self.assertEqual(best(d)["peak"], 1)

    def test_hard_and_integration_order_not_folded(self):
        for kind in ("needs", "merge_after"):
            data = evidence("api", "ui")
            for p in data["parts"]:
                p.update(bundle="same", outcome="Search")
            data["parts"][1][kind] = {"T1": "Approved API contract required"}
            self.assertEqual(best(data)["peak"], 1)
            self.assertEqual(len(best(data)["tickets"]), 2)
            self.assertTrue(cut.propose(data)["rejected"])

    def test_reject_cycles_unknowns_holds_and_unsafe_paths(self):
        for change in [dict(needs={"Z1":"Missing"}), dict(needs={"T1":"Self"}), dict(needs={"T2":""}),
                       dict(checks=[]), dict(checks=["missing"]), dict(writes=[]), dict(writes=["../x"]),
                       dict(writes=["C:\\x"]), dict(writes=["**"]), dict(labels=["needs-human-review"]),
                       dict(state="in_progress"), dict(hold=True), dict(reads=["?"]), dict(goal="x | y"),
                       dict(needs_owner=True), dict(decisions=["unresolved"]), dict(route="a|b"),
                       dict(writes=["a/../b"]), dict(writes=["src/dir./test"])]:
            data = evidence("one", "two")
            data["parts"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                cut.propose(data)
        data = evidence("first", "second")
        data["parts"][0]["needs"] = {"T2": "Contract"}
        data["parts"][1]["merge_after"] = {"T1": "Integration"}
        with self.assertRaisesRegex(ValueError, "cycle"):
            cut.propose(data)

    def test_serialization_does_not_create_a_chain_for_unrelated_work(self):
        d = evidence("shared", "two", "three")
        d["parts"][1]["reads"] = d["parts"][2]["reads"] = ["shared"]
        selected = best(d)
        self.assertEqual(selected["peak"], 2)
        self.assertEqual(selected["tickets"][1]["start"], selected["tickets"][2]["start"])

    def test_available_capacity_and_prioritize_bottleneck(self):
        d = evidence("short", "second", "contract", "dependent")
        d["slots"] = 2
        d["parts"][3]["needs"] = {"T3": "Contract"}
        d["parts"][3]["effort"] = 20
        plan = best(d)
        self.assertEqual(plan["critical_path"], ["T3", "T4"])
        self.assertEqual(plan["tickets"][0]["id"], "T3")
        self.assertEqual(plan["peak"], 2)
        d["slots"] = 1
        self.assertEqual(best(d)["peak"], 1)

    def test_generated_schedules_respect_every_dependency_and_capacity(self):
        rng = random.Random(203)
        for _ in range(200):
            n = rng.randint(2, 10)
            data = evidence(*(f"{i}.py" for i in range(n)))
            data["slots"] = rng.randint(1, n)
            data["costs"]["coordination"] = rng.randint(0, 5)
            for i, part in enumerate(data["parts"]):
                part["needs"] = {f"T{j+1}": "requires producer" for j in range(i) if rng.random() < .15}
                part["writes"] = [f"module{rng.randrange(5)}.py"]
                part["effort"] = rng.randint(1, 8)
                part["milestone"] = int(i > 0 and i >= n // 3)
            for plan in cut.propose(data)["candidates"]:
                self.assertLessEqual(plan["peak"], data["slots"])
                self.assertGreaterEqual(plan["elapsed"], plan["dependency_floor"])
                for x, y in permutations(plan["tickets"], 2):
                    if x["id"] in y["requires"] or (x["milestone"] == 0 and y["milestone"] > 0):
                        self.assertLessEqual(x["integrated"], y["start"])
                    if y["start"] < x["integrated"] and x["start"] < y["integrated"]:
                        self.assertFalse(set(x["writes"]) & set(y["writes"]))


if __name__ == "__main__":
    unittest.main()
