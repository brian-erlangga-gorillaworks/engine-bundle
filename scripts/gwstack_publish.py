"""First feature handoff. Publish only reviewed context on an existing remote base."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

MANIFEST = ".engine/handoff.json"
ALLOWED = re.compile(r"(docs/(prd|adr)/.+\.md|\.engine/(context\.json|plan\.md|golden/golden\.yaml|mocks/[^/]+/v[0-9]+/[^/]+\.(html|css|js|cjs|md))|verify/[^/]+\.(py|mjs|cjs|js))")
SHA = re.compile("[0-9a-f]{40}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(repo, *args, data=None, index=None):
    env = {k: v for k, v in os.environ.items() if k not in {
        "GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_NAMESPACE"}}
    env["GIT_TERMINAL_PROMPT"] = "0"
    if index:
        env["GIT_INDEX_FILE"] = str(index)
    result = subprocess.run(["git", "-C", str(repo), *args], input=data, env=env,
                            capture_output=True, timeout=120)
    require(result.returncode == 0, "Git failed during " + args[0] + ". Check access, refs and repository state.")
    return result.stdout.decode("utf8").strip()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode("utf8")


def destination(remote):
    if re.fullmatch(r"(?:https://github\.com/|git@github\.com:)[\w-]+/[\w.-]+", remote):
        return remote
    path = Path(remote)
    require(path.is_absolute() and not remote.startswith(("//", "\\\\")) and path.is_dir()
            and git(path, "rev-parse", "--is-bare-repository") == "true",
            "Use a GitHub repository URL without credentials or an absolute local bare repository.")
    return str(path.resolve())


def read_files(repo, names):
    require(len(set(names)) == len(names), "Repeated file")
    require(".engine/plan.md" in names and ".engine/golden/golden.yaml" in names
            and any(n.startswith("docs/prd/") for n in names), "Include the PRD, plan and checks")
    files = {}
    for n in sorted(names):
        require(ALLOWED.fullmatch(n) and re.fullmatch(r"[\w./ -]+", n) and
                not set(n.split("/")) & {".", "..", "", ".git"} and not any(
                    x.startswith(".") and x != ".engine" for x in n.split("/")), "Unexpected context path")
        path = repo / n
        require(path.resolve() == path and path.is_file() and path.stat().st_size <= 2_000_000,
                "Missing, linked or oversized file " + n)
        data = path.read_bytes().replace(b"\r\n", b"\n")
        require(data.strip() and b"\0" not in data, "Expected nonempty text")
        data.decode("utf8")
        files[n] = data
    return files


def prepare(repo, remote, project, branch, base_branch, names):
    repo = Path(repo).resolve()
    remote = destination(remote)
    require(Path(git(repo, "rev-parse", "--show-toplevel")).resolve() == repo, "Choose the product root")
    require(re.fullmatch(r"(feature|codex)/[a-z0-9][a-z0-9._-]*", branch)
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", base_branch)
            and branch.casefold() != base_branch.casefold(), "Expected a fresh feature branch")
    for ref in (branch, base_branch):
        git(repo, "check-ref-format", "refs/heads/" + ref)
    require(re.fullmatch(r"[\w.-]+", project), "Use the Linear project ID or local slug")
    files = read_files(repo, names)
    ref = "refs/heads/" + base_branch
    base = git(repo, "ls-remote", "--refs", remote, ref).split("\t")[0]
    require(SHA.fullmatch(base) and git(repo, "cat-file", "-t", base) == "commit",
            "Fetch the approved base before preparing the handoff")
    require(not git(repo, "ls-remote", "--refs", remote, "refs/heads/" + branch), "Branch already exists")
    manifest = dict(version=1, project=project, branch=branch, base=base, base_branch=base_branch,
                    files={n: digest(data) for n, data in files.items()})
    approval = digest(encode(dict(remote=remote, manifest=manifest)))
    return dict(remote=remote, manifest=manifest, approval=approval), files


def publish(repo, remote, project, branch, base_branch, names, approved):
    plan, files = prepare(repo, remote, project, branch, base_branch, names)
    require(approved == plan["approval"], "Approval differs. Review the current plan again.")
    manifest = plan["manifest"]
    files[MANIFEST] = encode(manifest)
    with tempfile.TemporaryDirectory() as tmp:
        index = Path(tmp) / "index"
        git(repo, "read-tree", manifest["base"], index=index)
        for path, data in files.items():
            blob = git(repo, "hash-object", "-w", "--stdin", data=data)
            git(repo, "update-index", "--add", "--cacheinfo", "100644", blob, path, index=index)
        tree = git(repo, "write-tree", index=index)
        commit = git(repo, "commit-tree", tree, "-p", manifest["base"], "-m", "Approved context for " + project)
    ref = "refs/heads/" + branch
    # Empty expected ref is a create-only compare-and-swap. Never replace an existing branch.
    git(repo, "push", "--no-follow-tags", "--force-with-lease=" + ref + ":", plan["remote"], commit + ":" + ref)
    require(git(repo, "ls-remote", "--refs", plan["remote"], ref) == commit + "\t" + ref,
            "Push result uncertain. Reconcile before retrying.")
    return dict(remote=plan["remote"], project=project, branch=branch, commit=commit, approval=approved)


def receive(folder, receipt):
    """Take the trusted publication receipt from Desk, never from a ticket body."""
    remote = destination(receipt["remote"])
    branch, commit = receipt["branch"], receipt["commit"]
    require(SHA.fullmatch(commit) and re.fullmatch(r"(feature|codex)/[a-z0-9][a-z0-9._-]*", branch),
            "Invalid receipt")
    folder = Path(folder).resolve()
    folder.mkdir(exist_ok=False, parents=True)
    git(folder, "init", "-q")
    git(folder, "fetch", "--no-tags", remote, "refs/heads/" + branch)
    require(git(folder, "rev-parse", "FETCH_HEAD") == commit, "Feature branch moved. Reconcile.")
    manifest = json.loads(git(folder, "show", commit + ":" + MANIFEST))
    require(digest(encode(dict(remote=remote, manifest=manifest))) == receipt["approval"]
            and manifest["project"] == receipt["project"] and manifest["branch"] == branch
            and git(folder, "show", "-s", "--format=%P", commit) == manifest["base"], "Wrong handoff")
    changed = git(folder, "diff", "--no-renames", "--name-only", "-z", manifest["base"], commit).rstrip("\0")
    require(set(changed.split("\0")) <= set(manifest["files"]) | {MANIFEST}, "Unexpected files")
    git(folder, "checkout", "-q", "--detach", commit)
    files = read_files(folder, list(manifest["files"]))
    require({n: digest(b) for n, b in files.items()} == manifest["files"], "Context mismatch")
    return dict(project=receipt["project"], commit=commit, files=sorted(files), state="verified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("preview", "publish"):
        p = sub.add_parser(action)
        for key in ("repo", "remote", "project", "branch", "base-branch"):
            p.add_argument("--" + key, required=True)
        p.add_argument("--file", dest="names", action="append", required=True)
        if action == "publish":
            p.add_argument("--approved", required=True)
    p = sub.add_parser("receive")
    p.add_argument("--folder", required=True)
    p.add_argument("--receipt", type=Path, required=True)
    args = vars(parser.parse_args())
    action = args.pop("action")
    if action == "preview":
        result = prepare(**args)[0]
    elif action == "publish":
        result = publish(**args)
    else:
        result = receive(args["folder"], json.loads(args["receipt"].read_text(encoding="utf8")))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(str(exc))
