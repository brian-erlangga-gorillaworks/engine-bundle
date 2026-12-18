"""Disposable Notes contract experiment. Fixed patches, real Git, HTTP and Chromium checks."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parents[2]
sys.path.insert(0, str(ENGINE / "scripts"))
import gwstack_proof as proof

START = "e34b3ca5aa5d02c57ba9e6c6f3d9e46fdc58925e"
MOCK = ".engine/mocks/notes-search/v1/index.html"
WRITES = {"service": ["server.mjs", "test/api.test.mjs"],
          "client": ["client/index.html", "test/client.test.cjs"]}
CHECKS = {"service": [["node", "--test", "test/api.test.mjs"],
                      ["node", str(ENGINE / "evals/checks/notes_search.mjs"), "."]],
          "client": [["node", "--test", "test/client.test.cjs"]]}
MUTANT = {"service": ("n.id === id", "n.id === id + 1", "EXACT_ID_SURVIVORS"),
          "client": ('createElement("mark")', 'createElement("span")', "MATCH_HIGHLIGHT")}
ENV = proof.environment()
ENV.update(GIT_TERMINAL_PROMPT="0", GWSTACK_LINEAR="off", GWSTACK_HEADLESS="1")
for name in tuple(ENV):
    if name.startswith("GIT_") and name != "GIT_TERMINAL_PROMPT":
        del ENV[name]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(repo, argv, *, content=None, negative=None):
    result = subprocess.run(argv, cwd=repo, input=content, capture_output=True, timeout=90, env=ENV,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    log = (result.stdout + result.stderr).decode(errors="replace")
    if negative:
        require(result.returncode == 1 and negative in log, f"Control must reject {negative}\n{log[-800:]}")
    elif result.returncode:
        raise RuntimeError(f"{argv} exited {result.returncode}\n{log[-1500:]}")
    return result.stdout


def git(repo, *args, **kwargs):
    return run(repo, ["git", "-c", "core.autocrlf=false", *args], **kwargs)


def clone(base, target):
    git(target.parent, "clone", "--quiet", "--no-hardlinks", "--no-checkout", str(base), str(target))
    git(target, "checkout", "-q", "--detach", START)
    git(target, "remote", "remove", "origin")
    require(git(target, "rev-parse", "HEAD").decode().strip() == START, "Wrong starter")
    return target


def fixture(name):
    return (HERE / (name + ".fixture")).read_text(encoding="utf8")


def prepare(repo, name):
    product, test = WRITES[name]
    if name == "service":
        original = (repo / product).read_text(encoding="utf8")
        prefix, marker, _ = original.partition("const body =")
        require(marker, "Unknown service source")
        body = prefix + fixture("api.mjs")
    else:
        mock = (repo / MOCK).read_text(encoding="utf8")
        prefix, marker, _ = mock.partition("<script>")
        require(marker, "Unknown mock source")
        body = prefix.replace("Notes · Search prototype", "Notes") + "<script>\n" + fixture("client.js")
        body += "</script>\n</body>\n</html>\n"
    (repo / product).parent.mkdir(exist_ok=True)
    (repo / product).write_text(body, encoding="utf8", newline="\n")
    (repo / test).write_text(fixture(Path(test).name), encoding="utf8", newline="\n")


def control(repo, name):
    prepare(repo, name)
    original, mutation, expected = MUTANT[name]
    path = repo / WRITES[name][0]
    source = path.read_text(encoding="utf8")
    require(source.count(original) == 1, "Mutation target drifted")
    path.write_text(source.replace(original, mutation), encoding="utf8", newline="\n")
    run(repo, CHECKS[name][0], negative=expected)
    return dict(lane=name, rejected=expected)


def lane(repo, name, start):
    began = monotonic()
    require(not git(repo, "status", "--porcelain"), "Expected a clean clone")
    prepare(repo, name)
    checks = []
    for argv in CHECKS[name]:
        before = monotonic()
        run(repo, argv)
        checks.append(dict(command=" ".join(argv).replace(str(ENGINE), "<engine>"), exit=0,
                           start=round(before-start, 3), end=round(monotonic()-start, 3)))
    git(repo, "add", "--", *WRITES[name])
    require(set(git(repo, "diff", "--cached", "--name-only").decode().splitlines()) == set(WRITES[name]),
            "Out-of-bounds patch")
    patch = git(repo, "diff", "--cached", "--binary")
    return dict(lane=name, writes=WRITES[name], start=round(began-start, 3), end=round(monotonic()-start, 3),
                checks=checks, patch=hashlib.sha256(patch).hexdigest()), patch


def wire(repo):
    server = repo / "server.mjs"
    source = server.read_text(encoding="utf8")
    before, old_page = source.split("const page = () =>", 1)
    _, after = old_page.split("const requests =", 1)
    source = 'import { readFileSync } from "node:fs";\n' + before
    source += 'const html = readFileSync(new URL("./client/index.html", import.meta.url));\n'
    source += 'const page = () => html;\n\nconst requests =' + after
    server.write_text(source, encoding="utf8", newline="\n")
    git(repo, "add", "--", "server.mjs")


def verify(repo):
    jobs, _, binding = proof.plan(repo)
    require([k for k, _, _ in jobs] == ["test", "e2e", *[f"checks.{i}" for i in range(1, 6)]],
            "Expected all seven frozen commands")
    checked = []
    for key, argv, expected in jobs:
        require(expected == 0, "Unexpected acceptance check")
        started = monotonic()
        output = run(repo, argv).decode(errors="replace")
        if key == "test":
            summary = set(output.splitlines())
            require({"# pass 8", "# fail 0", "# skipped 0"} <= summary,
                    "Expected the starter, API and six browser tests. " + output[-260:])
        if key in ("e2e", "checks.2", "checks.3", "checks.4", "checks.5"):
            require("390 passed" in output and "1440 passed" in output, "Missing viewport evidence")
        if key == "checks.1":
            require("bugs=0" in output, "Unexpected API result")
        checked.append(dict(id=key, exit=0, seconds=round(monotonic()-started, 3)))
    require(proof.plan(repo)[2] == binding, "Acceptance changed during verification")
    return checked


def experiment(starter, mode):
    with tempfile.TemporaryDirectory(prefix="notes-contract-") as tmp:
        root = Path(tmp)
        # Clone setup excluded from both schedules. Serial and parallel use identical copies.
        clones = {name: clone(starter, root/name) for name in WRITES}
        repo = clone(starter, root/"integrated")
        start = monotonic()
        with ThreadPoolExecutor(max_workers=2 if mode == "parallel" else 1) as pool:
            futures = [pool.submit(lane, clones[name], name, start) for name in WRITES]
            results = [f.result() for f in futures]
        elapsed = monotonic() - start
        lanes = [record for record, _ in results]
        overlap = max(0, min(row["end"] for row in lanes) - max(row["start"] for row in lanes))
        check_overlap = max(0, min(row["checks"][0]["end"] for row in lanes) -
                            max(row["checks"][0]["start"] for row in lanes))
        if mode == "parallel":
            require(check_overlap > 0, "No simultaneous lane checks observed")
        for _, patch in results:
            git(repo, "apply", "--index", "--binary", "-", content=patch)
        wire(repo)
        expected = set(WRITES["service"] + WRITES["client"])
        require(set(git(repo, "diff", "--cached", "--name-only").decode().splitlines()) == expected,
                "Starter checks or approved source changed")
        tree = git(repo, "write-tree").decode().strip()
        integration = monotonic() - start - elapsed
        checked = verify(repo)
        require(not git(repo, "status", "--porcelain", "--untracked-files=all").decode().count("??")
                and not git(repo, "diff") and git(repo, "write-tree").decode().strip() == tree,
                "Application changed during proof")
        return dict(mode=mode, lanes=lanes, overlap=round(overlap, 3), check_overlap=round(check_overlap, 3),
                    lane_seconds=round(elapsed, 3), integration_seconds=round(integration, 3), jobs=checked,
                    total_seconds=round(monotonic()-start, 3), tree=tree)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--starter", type=Path, required=True)
    parser.add_argument("--mode", choices=["serial", "parallel", "paired"], default="paired")
    parser.add_argument("--pairs", type=int, default=1)
    args = parser.parse_args()
    starter = args.starter.resolve(strict=True)
    require(args.pairs > 0 and (args.mode == "paired" or args.pairs == 1), "Use --pairs with --mode paired")
    report = dict(starter=START, kind="offline scripted patches, actual checks, no model", runs=[])
    with tempfile.TemporaryDirectory(prefix="notes-control-") as tmp:
        report["controls"] = [control(clone(starter, Path(tmp)/name), name) for name in WRITES]
    print("Controls passed", file=sys.stderr, flush=True)
    for pair in range(args.pairs):
        modes = ["serial", "parallel"] if args.mode == "paired" else [args.mode]
        if pair % 2:
            modes.reverse()
        for mode in modes:
            result = experiment(starter, mode)
            print(mode, "finished", result["total_seconds"], file=sys.stderr, flush=True)
            report["runs"].append(result)
    require(len({result["tree"] for result in report["runs"]}) == 1, "Schedules produced different trees")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
