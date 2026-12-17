"""Operator-pinned offline restore for selected Linux verification jobs.

This validates dependency provenance, not product behavior. The normal sandbox,
approved commands, result checks and independently verified tests still apply.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import xml.etree.ElementTree as ET

from gwstack_ship import Stop


def _unique(pairs):
    doc = dict(pairs)
    if len(doc) != len(pairs):
        raise Stop("Duplicate NuGet metadata key.")
    return doc


def _need(ok):
    if not ok:
        raise Stop("Offline NuGet inputs do not match the approved dependency set.")


def _child(root, name):
    # Each caller supplies previously checked components relative to an
    # operator-owned directory. Reject nested links even within that directory.
    path = root / name
    _need(path.is_relative_to(root) and path.is_file() and path.resolve() == path)
    return path


def _sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inventory(root, pin):
    """Require an exact flat feed, including every transitive package."""
    _need(root.is_absolute() and root.resolve() == root
          and {p.name for p in root.iterdir()} == {"feed", "packages.json"})
    raw = _child(root, "packages.json").read_bytes()
    _need(hashlib.sha256(raw).hexdigest() == pin)
    packages = json.loads(raw, object_pairs_hook=_unique)
    feed = root / "feed"
    _need(isinstance(packages, dict) and packages and feed.resolve() == feed
          and {f.name for f in feed.iterdir()} == set(packages))
    for name, digest in packages.items():
        _need(re.fullmatch(r"[a-z0-9_][a-z0-9._+-]*\.nupkg", name) and ".." not in name
              and _sha(_child(feed, name)) == digest)
    return packages


def verify_graph(assets, feed, cache, packages):
    """Assets hashes may use signature-stripped content. Hash actual cache bytes."""
    expected = {}
    for asset in assets:
        _need(set(asset["project"]["restore"]["sources"]) == {str(feed)}
              and set(asset["packageFolders"]) == {str(cache)}
              and isinstance(asset["libraries"], dict))
        for name, lib in asset["libraries"].items():
            if lib["type"] == "project":
                continue
            path = name.lower()
            _need(lib["type"] == "package" and lib["path"] == path
                  and re.fullmatch(r"[a-z0-9_][a-z0-9._-]*/[0-9][a-z0-9._+-]*", path)
                  and ".." not in path)
            filename = path.replace("/", ".") + ".nupkg"
            _need(filename in packages)
            expected[path + "/" + filename] = packages[filename]
    _need(expected and {s.split("/")[-1] for s in expected} == set(packages)
          and len(expected) == len(packages))
    return expected


def _runtime(cfg):
    policy = cfg["codex"]["offline_nuget"]
    _need(isinstance(policy, dict) and set(policy) == {"root", "sha256", "jobs"}
          and isinstance(policy["root"], str) and policy["jobs"] and isinstance(policy["jobs"], dict))
    root = Path(policy["root"])
    _need(sys.platform == "linux" and cfg.get("provider") == "codex"
          and isinstance(cfg["codex"].get("loopback_read_roots"), list)
          and str(root) in cfg["codex"]["loopback_read_roots"])
    for key in ("repo", "engine", "state_dir"):
        other = Path(cfg[key]).resolve()
        _need(not (root.is_relative_to(other) or other.is_relative_to(root)))
    for label, projects in policy["jobs"].items():
        _need(isinstance(label, str) and isinstance(projects, list) and projects
              and all(isinstance(p, str) and not Path(p).is_absolute() and "\\" not in p
                      and ".." not in Path(p).parts and Path(p).name == "project.assets.json"
                      and Path(p).parent.name == "obj" for p in projects)
              and len(set(projects)) == len(projects))
    return root, policy


_INVALID = (ValueError, OSError, TypeError, KeyError, AttributeError)


def preflight(cfg, jobs, *, check_files=True):
    try:
        root, policy = _runtime(cfg)
        _need(set(policy["jobs"]) <= {label for label, _, code in jobs if code == 0})
        if check_files:
            inventory(root, policy["sha256"])
    except _INVALID as exc:
        raise Stop("Cannot validate the offline NuGet runtime.") from exc


def environment(env, scratch, feed):
    # Start from the runner's already filtered environment. Never use a
    # developer's global packages folder, private registry or plugin settings.
    child = {k: v for k, v in env.items()
             if not k.upper().startswith(("NUGET", "RESTORE", "VSS_NUGET", "ARTIFACTS_CREDENTIALPROVIDER"))}
    config = ET.Element("configuration")
    sources = ET.SubElement(config, "packageSources")
    ET.SubElement(sources, "clear")
    ET.SubElement(sources, "add", key="offline", value=str(feed))
    ET.SubElement(ET.SubElement(config, "fallbackPackageFolders"), "clear")
    path = scratch / "nuget.config"
    ET.ElementTree(config).write(path, encoding="utf-8")
    return dict(child, RestoreConfigFile=str(path), DOTNET_CLI_HOME=str(scratch / "cli"),
                DOTNET_CLI_TELEMETRY_OPTOUT="1", NUGET_HTTP_CACHE_PATH=str(scratch / "http"),
                NUGET_PACKAGES=str(scratch / "cache"))


@contextmanager
def isolated(cfg, checkout, label, env, prefix):
    try:
        root, policy = _runtime(cfg)
    except _INVALID as exc:
        raise Stop("Invalid offline NuGet policy.") from exc
    if label not in policy["jobs"]:
        yield env
        return
    try:
        _need(prefix and "sandbox" in prefix and 'default_permissions="local_checks"' in prefix)
        packages = inventory(root, policy["sha256"])
    except _INVALID as exc:
        raise Stop("Cannot prepare the offline NuGet runtime.") from exc
    with tempfile.TemporaryDirectory(prefix="gwstack-restore-") as directory:
        scratch = Path(directory).resolve()
        child = environment(env, scratch, root / "feed")
        yield child
        try:
            cache = scratch / "cache"
            repo = Path(checkout).resolve()
            assets = [json.loads(_child(repo, name).read_bytes(), object_pairs_hook=_unique)
                      for name in policy["jobs"][label]]
            expected = verify_graph(assets, root / "feed", cache, packages)
            _need({p.relative_to(cache).as_posix() for p in cache.rglob("*.nupkg")} == set(expected))
            for name, digest in expected.items():
                _need(_sha(_child(cache, name)) == digest)
        except _INVALID as exc:
            raise Stop("Cannot verify the restored NuGet package graph.") from exc
