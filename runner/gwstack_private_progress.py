"""Operator-only Linear progress for a private return. Nothing here runs on the model worker."""
from __future__ import annotations

import json
import time

import gwstack_progress as progress
import gwstack_return_files as files

require = progress.require
digest = progress.digest
worker = progress.worker


class ReturnTracker:
    """Adapt the existing private return messages to a separately approved tracker.

    Construct under the operator claim lock. Pass receive to the existing
    exchange and close exactly once with the verified worker response.
    current must recheck external authorization, assignment, checkout and
    ownership. No credential, private result or Linear grant crosses the channel.
    """

    def __init__(self, session, grant, operator, current, journal, query):
        worker.validate(grant, time.time())
        policy = operator["linear_progress"]
        plan = policy["plan"]
        tasks = {entry["key"]: [issue] for issue, entry in session.scope.items()}
        additions = files.fields(session.scope)
        require(all((key in grant) == (key in additions)
                    and grant.get(key, {}) == additions.get(key, {}) == getattr(session, key, {})
                    for key in ("new_tests", "new_sources"))
                and "linear_progress" not in grant
                and operator == dict(grant, linear_progress=policy)
                and policy.get("mode") == f"private-return-v{files.version(additions)}"
                and policy.get("scope") == digest(session.scope)
                and session.grant == digest(grant) and session.head == grant["execution"]["head"]
                and session.chain == [session.head] and not session.admitted and not session.attempts
                and not session.accepted and not session.pending and not session.final
                and len(tasks) == len(session.scope) and tasks == plan["tasks"],
                "Private return and tracker scope disagree.")
        self.grant, self.operator = grant, operator
        self.session, self.current = session, current
        self.seal = digest(operator)
        self.failed = self.closed = self.handed_off = False
        self.tracker = progress.Tracker(operator, self._guard, journal, query, private_return=policy["mode"])

    def _guard(self):
        require(self.current() is not False, "Return is no longer authorized.")
        worker.validate(self.grant, time.time())
        require(self.seal == digest(self.operator) and self.session.grant == digest(self.grant)
                and self.operator["linear_progress"]["scope"] == digest(self.session.scope),
                "Return authorization or binding changed.")

    def _unit(self, stage, keys, reason=""):
        t = self.tracker
        t.apply(dict(grant=self.seal, seq=t.seq + 1, stage=stage, tasks=sorted(keys),
                     reason=reason, head=self.session.head))

    def _read(self, issue):
        t = self.tracker
        row = t.read(issue)
        tags = set(progress.labels(row))
        require(not tags.intersection({"agent-ready", "high-risk", "security", "prod-touch"}),
                "External claim or risk hold on private work.")
        if issue in self.session.scope:
            key = self.session.scope[issue]["key"]
            expected = (progress.REVIEW if key in t.finished else progress.ACTIVE if key in t.active else "Todo")
            require(row["state"]["name"] == expected
                    and row["state"]["type"] == ("unstarted" if expected == "Todo" else "started"),
                    "Live ticket no longer matches this return.")
        else:
            require(row["state"]["name"] in ("Todo", progress.ACTIVE, progress.REVIEW),
                    "Parent changed during private return.")
        return row

    def receive(self, event):
        """Acknowledge only after private verification and any tracker readback."""
        require(not self.failed and not self.closed, "Reconcile the prior exchange before continuing.")
        self.failed = True
        self._guard()
        t, session = self.tracker, self.session
        phase = event["phase"]
        require(event["grant"] == session.grant and not session.final and session.head == t.head,
                "Unexpected return grant or revision.")
        if phase == "finish":
            require(not t.active and t.finished == set(t.plan["tasks"])
                    and set(session.accepted) == set(session.scope), "Incomplete private return.")
            for issue in t.versions:
                self._read(issue)
            result = session.handle(event)
            require(result == "pass" and session.final, "Private projection missing.")
        else:
            issue = event["ticket"]
            require(issue in session.scope, "Unknown issue in return.")
            key = session.scope[issue]["key"]
            self._read(issue)
            parent = t.plan["rollup"].get(issue)
            if parent:
                self._read(parent)
            if phase == "pickup":
                require(key not in t.active | t.finished and issue not in session.admitted,
                        "Duplicate private pickup.")
                session.admission(event)
                self._unit("unit-build", [key])
                result = None
            else:
                require(key in t.active and issue in session.admitted, "Missing private claim.")
                if phase == "integrate":
                    require(session.pending and not session.pending.get("admitted"),
                            "Duplicate or missing integration request.")
                    session.admission(event)
                    result = None
                else:
                    require(phase in ("verify", "accepted"), "Unknown private return event.")
                    result = session.handle(event)
                    if phase == "accepted":
                        require(result == "pass" and issue in session.accepted,
                                "Missing accepted candidate.")
                        self._unit("unit-review", [key])
                    else:
                        require(result in ("pass", "regression"), "Unknown private verdict.")
        self._guard()
        self.failed = False
        return result

    def close(self, receipt):
        """Close the progress journal, without certifying host QA or issuing Done."""
        require(not self.closed and not self.failed, "Unconfirmed return or duplicate receipt.")
        self.failed = True
        self._guard()
        t, session = self.tracker, self.session
        require(receipt["closed"] is True and receipt["run"] == self.grant["run"]
                and receipt["grant"] == session.grant
                and worker.sessions_allowed(receipt["sessions"], self.grant["execution"]["session_limit"])
                and receipt["state"] in ("held", "returned") and not receipt.get("qa_ready"),
                "Mismatched private receipt.")
        if receipt["state"] == "returned":
            require(session.final and receipt.get("qa_ready") is False and not session.pending
                    and not t.active and t.finished == set(t.plan["tasks"]) and t.head == session.head
                    and set(session.accepted) == set(session.scope), "Incomplete return.")
            session.validate(receipt)
            for issue in t.versions:
                require(self._read(issue)["state"]["name"] == progress.REVIEW,
                        "Review status changed at close.")
        else:
            require(not session.final, "Conflicting terminal receipt.")
            if t.active or t.finished:
                self._unit("held", t.active or t.finished, "hold")
        self._guard()
        self.return_id = self._return_id(receipt)
        terminal = dict(terminal=True, state=receipt["state"], receipt=digest(receipt),
                        qa_ready=False, evidence=self.return_id)
        self.journal_id = digest(dict(run=self.grant["run"], grant=self.seal, events=t.events, **terminal))
        t.save(**terminal)
        require(digest(json.loads(t.path.read_bytes())) == self.journal_id, "Journal close failed.")
        t.closed = self.closed = True
        self.failed = False

    def _return_id(self, receipt):
        s = self.session
        return digest([receipt, s.grant, s.scope, s.accepted, s.attempts, s.head, s.final,
                       self.tracker.versions, self.seal])

    def operator_batch(self, receipt, repo, feature, base, check_live):
        """Bind an authenticated return to a separate host review, once.

        check_live must independently authorize host work against the current
        destination and ownership. The expired worker grant conveys no rights.
        """
        from gwstack_return import OperatorBatch

        require(self.closed and not self.failed and not self.handed_off
                and receipt["state"] == "returned" and callable(check_live),
                "A fresh, closed return is required.")

        def check(issue, branch, revision, grant):
            require(issue in self.session.scope and grant == self.session.grant
                    and (branch, revision) == (feature, base)
                    and self._return_id(receipt) == self.return_id
                    and digest(json.loads(self.tracker.path.read_bytes())) == self.journal_id,
                    "Return evidence changed after close.")
            self._read(issue)
            parent = self.tracker.plan["rollup"].get(issue)
            if parent:
                self._read(parent)
            return check_live(issue, branch, revision, grant) is True

        self.session.validate(receipt)
        for issue in self.session.scope:
            require(check(issue, feature, base, self.session.grant), "Host review is not authorized.")
        self.handed_off = True
        return OperatorBatch(self.session, receipt, repo, feature, base, check)
