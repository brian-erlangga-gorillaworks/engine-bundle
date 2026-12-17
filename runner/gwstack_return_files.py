"""Exact additions for private returns. V2 adds tests, v3 separately binds product sources."""
from __future__ import annotations

import re

ZERO = "0" * 40


def require(ok):
    if not ok:
        raise ValueError("New file path is absent from approval or conflicts with the source tree.")


def _parts(path):
    # Portable names only. No pathspecs, hidden folders, Windows devices, alternate
    # streams, trailing dots, build configuration, binaries or workflow files.
    require(type(path) is str and 0 < len(path) < 240)
    parts = path.split("/")
    for part in parts:
        require(re.fullmatch(r"[0-9a-zA-Z_][0-9a-zA-Z_.-]*", part)
                and not part.endswith(".")
                and part.lower() not in {"node_modules", "vendor", "bin", "obj", "dist"}
                and not re.fullmatch(r"(?i)(aux|con|prn|nul|com\d|lpt\d)", part.split(".")[0]))
    return parts


def _test_dir(part):
    return part.lower() in ("test", "tests", "e2e") or part.lower().endswith(".tests")


def validate_path(path):
    parts = _parts(path)
    require(any(map(_test_dir, parts[:-1])))
    require(re.fullmatch(r".+\.(spec|test|pc)\.(ts|js|tsx|jsx)|.+Tests?\.cs|test_.+\.py", parts[-1]))


def validate_source(path):
    """Allow only named implementation files in existing product directories."""
    parts = _parts(path)
    require(len(parts) > 1 and not any(map(_test_dir, parts[:-1])))
    require(not any(d.lower() in ("build", "scripts", "tools", "migrations", "config", "deploy",
                                   "generated", "properties", "fixtures") for d in parts[:-1]))
    name = parts[-1]
    require(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)*\.(?:cs|ts|tsx)", name)
            and not re.search(r"(?i)(?:^|[.-])(?:config|test|spec|pc|g|generated|d|playwright|vite|webpack|"
                              r"jest|program|startup|assemblyinfo|globalusings|appsettings|environment)(?:[.-]|$)"
                              r"|tests?\.cs$", name))


def classify(paths):
    """Only a proposal. Both the operator and worker must agree it is absent."""
    result = {}
    for path in sorted(paths):
        try:
            validate_path(path)
            field = "new_tests"
        except ValueError:
            validate_source(path)
            field = "new_sources"
        result.setdefault(field, []).append(path)
    return result


def declarations(scope, field="new_tests"):
    """The operator pins each set separately. Never infer permissions from a delta."""
    validate = {"new_tests": validate_path, "new_sources": validate_source}[field]
    result = {}
    for ticket, entry in scope.items():
        if field not in entry:
            continue
        paths = entry[field]
        require(type(paths) is list and paths and paths == sorted(set(paths)))
        for path in paths:
            validate(path)
            require(path in entry["paths"] and sum(
                p.casefold() == path.casefold() for row in scope.values() for p in row["paths"]) == 1)
        result[ticket] = paths
    return result


def fields(scope):
    return {key: items for key in ("new_tests", "new_sources") if (items := declarations(scope, key))}


def version(additions):
    return 3 if additions.get("new_sources") else 2 if additions.get("new_tests") else 1


def names(mapping):
    return [path for paths in mapping.values() for path in paths]


def check_absent(git, additions, *, sources=()):
    """Require the exact existing parent directory and no file, case or symlink conflict."""
    if not additions and not sources:
        return
    additions, sources = list(additions), list(sources)
    all_paths = additions + sources
    require(len({p.casefold() for p in all_paths}) == len(all_paths))
    entries = git("ls-files", "-z").decode("utf8").split("\0")[:-1]
    names = {}
    for entry in entries:
        parts = entry.split("/")
        for n in range(1, len(parts) + 1):
            name = "/".join(parts[:n])
            names.setdefault(name.casefold(), set()).add(name)
    for path in all_paths:
        (validate_source if path in sources else validate_path)(path)
        require(path.casefold() not in names)
        parts = path.split("/")
        for n in range(1, len(parts)):
            parent = "/".join(parts[:n])
            require(names.get(parent.casefold()) == {parent} and parent not in entries)


def allow_delta(change, adding):
    mode, new, old, oid, action = change.split()
    require(new == "100644" and re.fullmatch("[a-f0-9]{40}", oid) and oid != ZERO
            and re.fullmatch("[a-f0-9]{40}", old))
    if adding:
        require(mode == ":000000" and action == "A" and old == ZERO)
    else:
        require(mode == ":100644" and action == "M" and old != ZERO)
    return old, oid


def separate_checks(additions, verify_original, verify_tests):
    """Keep operator private evidence and a synthetic new-test check separate.

    Only the synthetic verifier receives proposed test files. It must discover
    and validate them against independent controls on a disposable checkout.
    Failure to run the check must raise, never turn into a successful receipt.
    """
    if not additions:
        return verify_original
    require(callable(verify_tests) and verify_tests is not verify_original)
    tests = frozenset(name for paths in additions.values() for name in paths)

    def check(overlay, delta):
        originals = {p: v for p, v in overlay.items() if p not in tests}
        modified = {p: v for p, v in delta.items() if p not in tests}
        if modified:
            verdict = verify_original(originals, modified)
            require(verdict in ("pass", "regression"))
            if verdict == "regression":
                return verdict
        # Recheck earlier new tests after a later change to the implementation.
        merged = {**overlay, **delta}
        targets = sorted(tests.intersection(merged))
        if targets:
            verdict = verify_tests(merged, targets)
            require(verdict in ("pass", "regression"))
            return verdict
        require(bool(modified))
        return "pass"

    return check
