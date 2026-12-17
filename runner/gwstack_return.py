"""Turn closed operator returns into isolated, unapproved Git candidates for fresh verification."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import gwstack
import gwstack_return_files as files


def require(condition):
    if not condition:
        raise ValueError("Returned ticket does not match the operator evidence or published base.")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def candidate(session, receipt, ticket, repo, feature, base, check_live):
    """Operator only. check_live verifies ownership, project, current destination and ticket admission.

    The worker commits belong to a different tree. Construct an independent single-ticket
    commit from the inspected blobs with an alternate index. No checkout, publication or
    promotion of the worker's reviews to evidence for the host revision.
    """
    root = Path(repo).resolve()
    require(re.fullmatch("[a-f0-9]{40}", base) and (root / ".git/objects").is_dir()
            and ticket in session.scope and set(session.scope) == set(session.accepted)
            and receipt.get("state") == "returned" and receipt.get("closed") is True
            and receipt.get("qa_ready") is False and session.pending is None)
    session.validate(receipt)
    guard = lambda: check_live(ticket, feature, base, session.grant)
    require(guard() is True)
    item = session.accepted[ticket]
    tip = item["tip"]
    require(re.fullmatch("[a-f0-9]{40}", tip))
    packet = json.loads((session.root / (tip + ".json")).read_bytes())
    require(digest(packet) == item["sha"] and packet["ticket"] == ticket
            and packet["grant"] == session.grant and packet["phase"] == "verify"
            and packet["tip"] == tip and packet["files"]
            and set(packet["files"]) <= set(session.scope[ticket]["paths"])
            and any(row == dict(ticket=ticket, tip=tip, sha=item["sha"], status="pass")
                    for row in session.attempts))
    key = session.scope[ticket]["key"]
    with tempfile.TemporaryDirectory() as td:
        env = {name: os.environ[name] for name in ("PATH", "SystemRoot", "TEMP", "TMP", "HOME", "USERPROFILE")
               if name in os.environ}
        env.update(GIT_INDEX_FILE=str(Path(td) / "index"), GIT_TERMINAL_PROMPT="0",
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_LITERAL_PATHSPECS="1", GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
        def git(*args, data=None):
            return subprocess.run(["git", "--no-replace-objects", "-C", str(root), "-c",
                                   "core.hooksPath=" + td, *args], env=env, input=data,
                                  capture_output=True, check=True, timeout=90,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout

        def current():
            require(git("symbolic-ref", "HEAD").decode().strip() == "refs/heads/" + feature
                    and git("rev-parse", "HEAD").decode().strip() == base and guard() is True)

        current()
        # The transport indexes by tracker ID, while ticket checks use plan-local IDs.
        # Verify the entire returned scope against committed inputs before writing any ref.
        plan = git("show", base + ":.engine/plan.md").decode("utf-8-sig")
        bindings = gwstack.plan_bindings(plan, list(session.scope))
        for issue, row in bindings.items():
            entry = session.scope[issue]
            require(row["id"] == entry["key"] and row["touches"]
                    and sorted(row["touches"]) == sorted(entry["paths"]))
        git("read-tree", base)
        declarations = files.fields(session.scope)
        require(all(getattr(session, key, {}) == declarations.get(key, {})
                    for key in ("new_tests", "new_sources")))
        files.check_absent(git, files.names(declarations.get("new_tests", {})),
                           sources=files.names(declarations.get("new_sources", {})))
        additions = {name for group in declarations.values() for name in group.get(ticket, ())}
        paths = sorted(packet["files"])
        require(len({name.casefold() for name in paths}) == len(paths))
        for name in paths:
            require(not re.search(r"[:\\\x00-\x1f]", name) and not name.startswith(("/", "-", "."))
                    and all(part not in ("", ".", "..") and part.lower() != ".git" for part in name.split("/")))
            old, new, encoded = packet["files"][name]
            data = base64.b64decode(encoded, validate=True)
            require(0 < len(data) <= 524288 and b"\0" not in data and data == session.overlay[name]
                    and old != new and re.fullmatch("[a-f0-9]{40}", old))
            if name in additions:
                require(old == files.ZERO and name not in session.source)
                data.decode("utf8")
            else:
                require(git("ls-files", "-s", "-z", "--", name) == f"100644 {old} 0\t{name}\0".encode()
                        and git("cat-file", "blob", old) == session.source[name])
            require(git("hash-object", "-w", "--stdin", data=data).decode().strip() == new)
            flags = ["--add"] if name in additions else []
            git("update-index", *flags, "--cacheinfo", "100644", new, name)
        tree = git("write-tree").decode().strip()
        require(sorted(git("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-only",
                           "-z", base, tree, "--").decode().split("\0")[:-1]) == paths)
        # Use a fixed identity and deterministic timestamp for a retry of this exact receipt.
        for role in ("AUTHOR", "COMMITTER"):
            env.update({f"GIT_{role}_NAME": "GWStack candidate", f"GIT_{role}_EMAIL": "candidate@localhost",
                        f"GIT_{role}_DATE": git("show", "-s", "--format=%cI", base).decode().strip()})
        head = git("commit-tree", tree, "-p", base, "-m", f"{ticket} Prepare returned ticket for review").decode().strip()
        ref = "refs/gwstack/candidates/" + head
        current()
        if not git("for-each-ref", "--format=%(refname)", ref):
            git("update-ref", ref, head, "0" * 40)
        require(git("rev-parse", ref).decode().strip() == head)
        current()
        return dict(ticket=key, tracker_id=ticket, branch=feature, base=base, head=head, tree=tree, ref=ref,
                    paths=paths, state="needs_verification", qa_ready=False, rounds=[])


class OperatorBatch:
    """Consume one authenticated return in the operator process, never in a worker config.

    check_live checks the published base, ownership, issue admission and grant identity.
    The loop separately authorizes host operations. Neither callback can grant QA.
    """

    def __init__(self, session, receipt, repo, feature, base, check_live):
        self._session = session
        self._receipt = receipt
        self._root = Path(repo).resolve()
        self._feature, self._base, self._check = feature, base, check_live
        self._seal = self._identity()
        self._records = None
        self._used = set()

    def _identity(self):
        return digest([self._receipt, self._session.grant, self._session.scope,
                       self._session.accepted, self._session.attempts])

    def prepare(self, cfg, branch, head, picks):
        """Freeze every admitted candidate before the first sibling advances local HEAD."""
        import gwstack_ship as ship
        require(self._records is None and self._identity() == self._seal
                and self._receipt.get("grant") == self._session.grant
                and self._root == Path(cfg["repo"]).resolve()
                and branch == self._feature and head == self._base
                and cfg.get("provider") == "codex" and not cfg.get("desk")
                and not cfg["codex"].get("portable_build_only"))
        policy = cfg.get("delivery") or {}
        require(policy.get("publish_tickets") is True and policy.get("feature") == branch
                and isinstance(policy.get("tickets"), list)
                and set(policy["tickets"]) == set(self._session.scope)
                and len(policy["tickets"]) == len(self._session.scope) == len(picks) == len(dict(picks)))
        ship.pin(cfg, branch, head)
        records = {}
        for issue, entry in self._session.scope.items():
            key = entry["key"]
            require(key not in records and key in cfg["codex"]["ticket_checks"]
                    and sorted(dict(picks).get(key, ())) == sorted(entry["paths"]))
            records[key] = candidate(self._session, self._receipt, issue, self._root, branch, head, self._check)
        ship.pin(cfg, branch, head)
        self._records = records

    def current(self, key):
        row = self._records[key]
        require(self._identity() == self._seal and
                self._check(row["tracker_id"], self._feature, self._base, self._session.grant) is True)
        self._session.validate(self._receipt)

    def confirm_live(self):
        """Recheck the whole returned scope before QA signoff and each publication."""
        require(self._records and set(self._records) == self._used and self._identity() == self._seal)
        self._session.validate(self._receipt)
        for row in self._records.values():
            require(self._check(row["tracker_id"], self._feature, self._base, self._session.grant) is True)

    def import_lane(self, worker, key, head):
        """Fast-forward a disposable clean lane only. All checks and reviews follow this step."""
        import gwstack_ship as ship
        self.current(key)
        row = self._records[key]
        root = Path(worker["repo"]).resolve()
        tip, branch = row["head"], row["branch"]
        require(key not in self._used and head == self._base and worker["_ticket"] == key
                and not root.is_relative_to(self._root) and not self._root.is_relative_to(root)
                and set(row["paths"]) <= set(worker["_allowed_paths"]))
        ship.pin(worker, branch, head)
        def git(*args):
            return gwstack.git(str(root), "--no-replace-objects", *args).strip()

        require(not git("remote") and Path(git("rev-parse", "--show-toplevel")).resolve() == root)
        self._used.add(key)
        git("fetch", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules", str(self._root), row["ref"])
        require(git("show", "-s", "--format=%H %P %T", tip).split() == [tip, head, row["tree"]])
        self.current(key)
        git("merge", "--ff-only", "--no-overwrite-ignore", tip)
        ship.pin(worker, branch, tip)
        self.current(key)
        return dict(spell="ship", ok=True, subtype="success", sessions=0,
                    report=dict(spell="ship", outcome="done", head=tip, branch=branch,
                                changed_files=list(row["paths"]), summary="Imported for fresh verification."))
