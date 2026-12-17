"""One operator-approved local feature loop. No network listener or publication."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import re
import socket
import time

import gwstack_desk as desk
import gwstack_recovery as recovery

r = desk.runner
require = desk.require
digest = desk.ready.ticket.digest


def base_revision(cfg):
    for prefix in ("refs/remotes/origin/", "refs/heads/"):
        ref = prefix + cfg["base_branch"]
        revision = r.gwstack.git(cfg["repo"], "rev-parse", "--verify", "--quiet",
                                ref + "^{commit}", check=False).strip()
        if revision:
            return revision
    raise r.ship.Stop("Missing review base.")


def scope(repo, *, contract_repo=None, cfg=None):
    # Freeze the approved checks and their local drivers. New prevention cases may accumulate.
    jobs, hashes, _ = r.proof.worker_inputs(cfg, contract_repo or repo)
    root = Path(repo).resolve()
    drivers = {}
    for _, argv, _ in jobs:
        for arg in argv:
            file = (root / arg).resolve()
            if file.is_relative_to(root) and file.is_file():
                drivers[arg] = hashlib.sha256(file.read_bytes()).hexdigest()
    return digest([jobs, hashes, drivers])


def validate_ticket_drivers(repo, rows, *, cfg=None):
    """A driver passed by path is frozen. It cannot also be a ticket deliverable."""
    root = Path(repo).resolve()
    jobs, _, _ = r.proof.worker_inputs(cfg, root)
    for label, argv, _ in jobs:
        for arg in argv:
            if not arg or arg.startswith("-"):
                continue
            path = (root / arg).resolve()
            if path == root or not path.is_relative_to(root):
                continue
            if not path.is_file() and not path.suffix and "/" not in arg:
                continue
            for row in rows:
                if row["state"] not in ("ready", "todo"):
                    continue
                for raw in row["touches"]:
                    name = raw.strip().strip(chr(96))
                    if not name:
                        continue
                    target = (root / name).resolve()
                    if path == target or path.is_relative_to(target):
                        raise ValueError(f"{row['id']} writes frozen check {label} ({path.relative_to(root)}). "
                                         "Supply the test before approval and separate writable files.")


def confirm_unit_scope(repo, expected, *, contract_repo=None, cfg=None):
    if scope(repo, contract_repo=contract_repo, cfg=cfg) != expected:
        raise r.ship.Stop("Ticket changed the approved verification drivers.")


def return_additions(cfg):
    """Compute candidate additions from the worker index independently of the operator."""
    import gwstack_return_files as files
    require(r.proof.portable_only(cfg), "Source additions need an isolated host return.")
    repo = Path(cfg["repo"]).resolve()
    rows = r.gwstack.plan_tickets((repo / ".engine/plan.md").read_text(encoding="utf-8-sig"),
                                  strict=True, include_tracker=True)
    selected = cfg["codex"]["ticket_checks"]
    names = r.gwstack.git(str(repo), "ls-files", "-z").split("\0")
    tracked = set(names)
    scope = {}
    for row in rows:
        if row["id"] not in selected:
            continue
        ticket = row["tracker_id"]
        require(ticket and ticket not in scope and row["state"] in ("todo", "ready"),
                "Reconcile the filtered worker selection.")
        paths = r.owners.path_scope(row["touches"])
        missing = [p for p in paths if p not in tracked]
        require(all((repo / p).resolve() == repo / p and not (repo / p).exists()
                    and not (repo / p).is_symlink() for p in missing), "Worker source conflicts with an addition.")
        scope[ticket] = dict(paths=paths, **files.classify(missing))
    require(len(scope) == len(selected), "Missing portable ticket.")
    declared = files.fields(scope)
    files.check_absent(lambda *_: "\0".join(names).encode(), files.names(declared.get("new_tests", {})),
                       sources=files.names(declared.get("new_sources", {})))
    return declared


def check_return_binding(cfg, grant, host_return):
    for key in ("new_tests", "new_sources"):
        require(grant.get(key, {}) == getattr(host_return, key, {}) and (key not in grant or bool(grant[key])),
                "New files need an exact host return binding.")
    if "new_sources" in grant:
        require(return_additions(cfg) == {key: grant[key] for key in ("new_tests", "new_sources") if key in grant},
                "Source approval differs from the worker plan.")


def describe(cfg):
    repo = Path(cfg["repo"]).resolve()
    state = Path(cfg["state_dir"])
    info = cfg["desk"]
    opts = cfg["codex"]
    require(state.is_absolute() and not state.resolve().is_relative_to(repo)
            and Path(cfg["engine"]).resolve() == Path(r.ENGINE).resolve()
            and not Path(r.ENGINE).resolve().is_relative_to(repo)
            and cfg["provider"] == "codex" and (opts["parallel_builders"] == 1 or
                ((opts["parallel_builders"] == "auto" or (type(opts["parallel_builders"]) is int and opts["parallel_builders"] >= 2))
                 and isinstance(opts.get("ticket_checks"), dict) and bool(opts["ticket_checks"])))
            and opts.get("focused_repairs") is True and cfg["delivery"]["enabled"] is False
            and cfg["delivery"]["autonomous"] is False and not any(k.startswith("_") for k in cfg),
            "Use isolated local Codex with one builder or mapped ticket checks.")
    require(all(isinstance(info[k], str) and info[k].strip() for k in ("repository", "project", "slot")),
            "Missing Desk identity.")
    branch, head = r.ship.feature(cfg)
    r.ship.pin(cfg, branch, head)
    identity = r.gwstack.load_status(repo)["run"]
    # A project may store the canonical Linear URL while Desk assigns its UUID.
    # Accept that alias only when the operator pins both and the project agrees.
    permitted = {None, "", info["project"]}
    delivery = cfg["delivery"]
    project_url = delivery.get("linear_project")
    if (delivery.get("linear_project_id") == info["project"] and isinstance(project_url, str)
            and project_url.startswith("https://linear.app/") and "/project/" in project_url
            and (r.gwstack.load_config(str(repo)).get("linear") or {}).get("project") == project_url):
        permitted.add(project_url)
    require(identity.get("linear_project") in permitted
            and identity.get("branch") in (None, "", branch), "Project identity mismatch.")
    plan = (repo / ".engine/plan.md").read_text(encoding="utf-8-sig")
    rows = r.gwstack.plan_tickets(plan, strict=True)
    require(rows, "Missing local tickets.")
    if opts.get("portable_ticket_checks") is not None or (opts.get("ticket_checks") and
                                                          (repo / ".engine/golden/files").is_dir()):
        r.proof.ticket_policy(cfg, r.proof.worker_inputs(cfg, repo)[0])
    if opts.get("ticket_checks"):
        validate_ticket_drivers(repo, rows, cfg=cfg)
    base = base_revision(cfg)
    require(base != head and r.gwstack.git(repo, "merge-base", base, head).strip() == base,
            "Reconcile the feature with its review base.")
    manifest = repo / ".engine/handoff.json"
    if manifest.exists():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        require((data["project"], data["branch"], data["base"], data["base_branch"]) ==
                (info["project"], branch, base, cfg["base_branch"]), "Wrong publication context.")
    targets = {p: r.codex.target(cfg, p) for p in ("ship", "sweep", "review")}
    if opts["escalate"]:
        targets["repair"] = r.codex.target(dict(cfg, _escalated=True), "ship")
    return dict(version=1, action="feature-ship", host=socket.gethostname(), provider="codex",
                repository=info["repository"], project=info["project"], slot=info["slot"],
                profile=digest(str(r.codex.subscription.profile("codex"))),
                branch=branch, head=head, base=base, config=digest(cfg), scope=scope(repo, cfg=cfg),
                engine=desk.engine_digest(), targets=targets, session_limit=opts["run_sessions"])


MAX_APPROVAL_SECONDS = 24 * 60 * 60
# Transport can wait for a terminal receipt. The worker independently checks the grant.
RECEIPT_TIMEOUT = MAX_APPROVAL_SECONDS + 300


def sessions_allowed(count, limit):
    return (type(count) is int and count >= 0 and r.codex.valid_session_limit(limit)
            and (limit == "continuous" or count <= limit))


OWNER_GUIDANCE_VERSION = 1


def validate(grant, now):
    if "owner_guidance" in grant:
        note = grant["owner_guidance"]
        require(type(note) is str and note == note.strip() and 0 < len(note) <= 1200
                and all(c.isprintable() or c == "\n" for c in note),
                "Invalid feature guidance.")
    require(grant["active"] is True and grant["execution"]["action"] == "feature-ship"
            and grant["execution"]["version"] == 1 and grant["execution"]["provider"] == "codex"
            and re.fullmatch("[a-f0-9]{32}", grant["run"])
            and isinstance(grant["approval"], str) and grant["approval"].strip()
            and type(grant["expires"]) is int and 0 < grant["expires"] - now <= MAX_APPROVAL_SECONDS,
            "Missing or expired feature approval.")


class Progress:
    """Emit only validated task IDs and revision metadata. The worker has no tracker client."""
    def __init__(self, cfg, grant, emit):
        self.repo, self.emit, self.key = cfg["repo"], emit, digest(grant)
        self.seq, self.active, self.finished = 0, set(), set()
        self.failed = self.closed = False
        self.head = self.start = grant["execution"]["head"]
        policy = grant["linear_progress"]
        require("mode" not in policy, "Operator-only progress cannot run on a worker.")
        self.allowed = set(policy["plan"]["tasks"])
        require(callable(emit) and policy["approved"] is True and policy["approval"].strip()
                and policy["plan"]["project"] == grant["execution"]["project"]
                and self.allowed and self.allowed == self.pending(), "Reconcile the approved plan mapping.")

    def pending(self):
        text = (Path(self.repo) / ".engine/plan.md").read_text(encoding="utf-8-sig")
        return {row["id"] for row in r.gwstack.plan_tickets(text, strict=True)
                if row["state"] in ("todo", "ready")}

    def send(self, stage, tasks, reason=""):
        self.seq += 1
        event = dict(grant=self.key, seq=self.seq, head=self.head, stage=stage,
                     tasks=sorted(tasks), reason=reason)
        self.failed = True
        try:
            require(self.emit(event) == digest(event), "Missing event acknowledgment.")
        except Exception:
            raise r.ship.Stop("Tracker acknowledgment missing. Reconcile the run.") from None
        self.failed = False

    def claim_unit(self, key, head):
        require(head == self.head and key in self.pending() and key in self.allowed - self.active - self.finished,
                "Unexpected ticket claim.")
        self.active.add(key)
        self.send("unit-build", {key})

    def finish_unit(self, key, head):
        require(head != self.head and key in self.active and
                self.pending() == self.allowed - self.finished - {key}, "Unexpected ticket revision.")
        self.head = head
        self.send("unit-review", {key})
        self.finished.add(key)
        self.active.remove(key)

    def before(self, phase, head, selected=None):
        require(head == self.head or self.active, "Unexpected revision.")
        self.head = head
        if phase == "ship":
            picks = r.ship.gwstack_queue.decide(self.repo, local_plan=True)["dispatch"]
            batch = {p["id"] for p in picks}
            if selected is not None:
                require(selected and selected <= batch and not self.active, "Unexpected ticket assignment.")
                batch = selected
            if not self.active:
                self.active = batch or self.finished.copy()  # Feature-wide repair after QA.
                self.start = head
            require(self.active and self.active <= self.allowed, "Missing active work.")
            self.send("build", self.active)
        else:
            require(not self.active and self.finished == self.allowed, "Incomplete batch.")
            self.send("check", self.finished)

    def committed(self, head):
        self.head = head
        require(head != self.start and self.pending() == self.allowed - self.finished - self.active,
                "Commit and approved task status disagree.")
        self.send("review", self.active)
        self.finished.update(self.active)
        self.active.clear()

    def ready(self, head):
        require(head == self.head and self.finished == self.allowed and not self.active,
                "Unverified work remains.")
        self.send("qa-ready", self.finished)
        self.closed = True

    def stopped(self, steps):
        require(not self.failed and not self.closed, "Unknown tracker outcome. Reconcile before retrying.")
        if self.active or self.finished:
            report = steps[-1].get("report", {}) if steps else {}
            summary = str(report.get("summary", ""))
            reason = ("uncommitted" if report.get("checkout_issue") == "uncommitted" else
                      "budget" if "budget" in summary.lower() else
                      "build" if self.active else "verification")
            self.send("held", self.active or self.finished, reason)


async def run(config, expected, *, emit=None, admit_unit=None, host_return=None):
    """The trusted worker owns both files. Only a digest crosses the dispatch boundary."""
    config = Path(config).resolve(strict=True)
    approval = config.with_name("approved.json")
    cfg = r.load_config(config)
    repo = Path(cfg["repo"]).resolve()
    require(not config.is_relative_to(repo) and not approval.is_symlink()
            and re.fullmatch("[a-f0-9]{64}", expected), "Invalid worker inputs.")

    def read():
        grant = json.loads(approval.read_text(encoding="utf-8"))
        require(digest(grant) == expected, "Feature approval changed.")
        validate(grant, time.time())
        return grant

    with r.project_lock(cfg):
        grant = read()
        spec = describe(cfg)
        check_return_binding(cfg, grant, host_return)
        require(digest(spec) == digest(grant["execution"]), "Stale machine, scope or checkout.")
        marker = Path(cfg["state_dir"]) / ("feature-" + grant["run"] + ".json")
        require(not marker.exists(), "Reconcile the previous attempt.")
        require(not r.paused(cfg), "Worker paused.")
        r.codex.preflight(cfg, "ship")
        require(not r.check_config(cfg), "Worker preflight held.")
        for target in spec["targets"].values():
            r.codex.subscription.authorize(cfg, "codex", target)
        opts = cfg["codex"]
        budget = min(r.budget_left(cfg), opts.get("initial_sessions", r.allowance(cfg, "run")))
        require(budget >= 2 and not r.capacity_problem(cfg, budget), "Insufficient QA budget.")
        plan = repo / ".engine/plan.md"
        original = plan.read_text(encoding="utf-8-sig")

        def guard(phase, branch, head):
            read()
            require(not r.paused(cfg) and digest(r.load_config(config)) == spec["config"]
                    and desk.engine_digest() == spec["engine"] and branch == spec["branch"]
                    and base_revision(cfg) == spec["base"]
                    and digest(str(r.codex.subscription.profile("codex"))) == spec["profile"]
                    and r.gwstack.git(repo, "merge-base", spec["head"], head).strip() == spec["head"]
                    and recovery._state_only(original, plan.read_text(encoding="utf-8-sig"))
                    and scope(repo, cfg=cfg) == spec["scope"], "Reconcile changed feature inputs.")
            if phase != "commit":
                r.ship.pin(cfg, branch, head)
            if phase == "ready":
                r.codex.subscription.authorize(cfg, "codex", spec["targets"]["review"])

        progress = Progress(cfg, grant, emit) if "linear_progress" in grant else None
        require((progress is not None) == (emit is not None), "Unexpected progress channel.")
        guard("ship", spec["branch"], spec["head"])
        receipt = dict(run=grant["run"], grant=expected, state="started")
        with marker.open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream)
        def before_commit(branch, head):
            try:
                guard("commit", branch, head)
            except Exception:
                raise r.ship.Stop("Approval or proof changed. Inspect uncommitted changes.") from None

        def unit_scope(checkout):
            if opts.get("portable_ticket_checks") is not None:
                # Check driver bytes in the clone, while only the host reads private samples.
                confirm_unit_scope(checkout, spec["scope"], contract_repo=repo, cfg=cfg)
            else:
                confirm_unit_scope(checkout, spec["scope"])

        scoped = dict(cfg, _pr_base=spec["base"], _before_commit=before_commit, _unit_scope=unit_scope)
        if opts.get("rolling_queue"):
            require(callable(admit_unit), "Rolling work requires live pickup and integration checks.")
        if admit_unit is not None:
            scoped["_admit_unit"] = admit_unit
        if host_return is not None:
            require(r.proof.portable_only(cfg) and not progress and callable(admit_unit),
                    "Private return requires a scoped worker and live admission.")
            scoped.update(_host_verify=host_return.verify, _host_integrated=host_return.integrated,
                          _host_finish=host_return.finish)
        # Guidance accompanies an approved job. It never participates in ticket selection.
        scoped["_owner_guidance"] = grant.get("owner_guidance", "")
        steps = await r.loop(scoped, notify=lambda _: None, authorize_phase=guard, progress=progress)
        if progress and not r.completed(steps):
            read()
            # A missing acknowledgement must never become a successful receipt or a retry.
            stop = marker.with_name("stop-" + grant["run"] + ".json")
            pending = dict(receipt, state="stopped", tracker="unconfirmed",
                           sessions=sum(step.get("sessions", 0) for step in steps))
            r.atomic_json(stop, pending)
            progress.stopped(steps)
            r.atomic_json(stop, dict(pending, tracker="acknowledged"))
        receipt.update(state="held", sessions=sum(step.get("sessions", 0) for step in steps))
        if host_return is not None and steps and steps[-1].get("returned") is True:
            head = steps[-1]["head"]
            guard("ready", spec["branch"], head)
            receipt.update(state="returned", head=head, proof=steps[-1]["proof"], qa_ready=False,
                           tickets=steps[-1]["tickets"])
        if r.completed(steps):
            require(not r.proof.portable_only(cfg), "Full verification belongs on the original host.")
            report = steps[-1]["report"]
            guard("ready", report["branch"], report["head"])
            receipt.update(state="qa-ready", head=report["head"], proof=digest(report["verification"]))
        r.atomic_json(marker, receipt)
        return receipt


def dispatch(registry, transport, claims, read, send):
    """Desk side. read supplies a trusted approved feature grant. send is fixed to a worker,
    receives only its grant hash and must return the authenticated terminal response.
    """
    grant = read()
    spec = grant["execution"]
    key = digest(grant)
    host, slot = spec["host"], spec["slot"]
    require(r.codex.valid_session_limit(spec.get("session_limit")), "Invalid approved session policy.")

    def current(*, final=False):
        validate(grant, time.time())
        require(key == digest(read()) and spec["engine"] == desk.engine_digest(), "Approval changed.")
        fleet = registry.read()
        rows = [m for m in fleet["machines"] if m["host"] == host]
        require(len(rows) == 1, "Ambiguous host.")
        row = rows[0]
        check = fleet["checks"][f"{host}/1/{slot}"]
        require(row["paused"] is False and row["scope"] == "project/" + spec["project"]
                and type(row["profile"]) is int and row["profile"] == 1 and row.get("slot", "primary") == slot
                and {"model": row["model"], "effort": row["effort"]} == spec["targets"]["ship"]
                and check["state"] == "plan" and (final or 0 <= time.time() - check["start"] <= 300),
                "Machine paused, changed or missing a fresh plan login.")

    current()
    job = transport.Work("feature-" + grant["run"], spec["repository"], spec["head"], (".engine",))
    token = claims.acquire(host, job, {job}, set(), isolated=False)
    require(token, "Worker or repository reserved.")
    uncertain = False
    try:
        current()
        uncertain = True
        if "linear_progress" in grant:
            response = send(host, key, grant, lambda: current(final=True))
        else:
            response = send(host, key)
        require(response["run"] == grant["run"] and response["grant"] == key
                and sessions_allowed(response["sessions"], spec["session_limit"])
                and (response["state"] == "held" or (response["state"] == "qa-ready"
                     and response["sessions"] >= 2 and re.fullmatch("[0-9a-f]{40}(?:[0-9a-f]{24})?", response["head"])
                     and re.fullmatch("[0-9a-f]{64}", response["proof"]))), "Uncertain worker response.")
        if response["state"] == "qa-ready":
            # The run can outlast the initial login snapshot. Revalidate the approval and assignment.
            current(final=True)
        uncertain = False
        return response
    finally:
        if not uncertain:
            require(claims.release(job.key, token), "Claim changed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["describe", "release", "run"])
    parser.add_argument("--config", required=True)
    parser.add_argument("--grant")
    args = parser.parse_args()
    try:
        if args.action in ("describe", "release"):
            cfg = r.load_config(args.config)
            result = describe(cfg)
            if args.action == "release":
                # This is a binding for operator review. It never creates a grant.
                result = {k: result[k] for k in ("version", "host", "project", "slot", "repository",
                                                  "head", "branch", "base", "config", "engine", "scope")}
                result["ownership"] = digest(r.owners.load(cfg["repo"]))
        else:
            result = asyncio.run(run(args.config, args.grant))
    except Exception:
        # Unexpected exceptions may contain credentials, CLI output or client paths.
        print(json.dumps({"state": "reconcile"}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
