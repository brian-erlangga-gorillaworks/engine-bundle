"""Run an operator-pinned pair of ticket tests. Missing implementations are red, never skipped."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

DRIVER = "<engine>/scripts/gwstack_evidence.py"
IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,79}")
PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def safe(name):
    return isinstance(name, str) and bool(name) and all(
        PART.fullmatch(p) and not p.endswith(".") for p in name.split("/"))


def validate(kind, ticket, config, test, projects):
    require(IDENT.fullmatch(ticket) and safe(test) and safe(config), "Invalid test scope")
    source, settings = PurePosixPath(test), PurePosixPath(config)
    require(settings.parent in source.parents and test != config, "Unrelated test project")
    if kind == "dotnet":
        require(not projects and config.endswith(".csproj") and test.endswith(".cs")
                and IDENT.fullmatch(source.name.split(".")[0]), "Expected a .NET fixture")
    else:
        require(kind == "playwright" and config.endswith("/playwright.config.ts")
                and test.endswith(".spec.ts") and projects and len(set(projects)) == len(projects)
                and all(IDENT.fullmatch(x) for x in projects), "Pin the exact browser matrix")


def command(kind, ticket, config, test, projects=()):
    validate(kind, ticket, config, test, projects)
    return " ".join(["python", "-B", DRIVER, kind, ticket, config, "--test=" + test, *projects])


def markers(ticket):
    # The full ticket and trailing separator prevent T1 from matching T10.
    return (ticket.replace("-", "_") + "_Journey_", ticket.replace("-", "_") + "_Rejects_")


def trx(root, ticket, fixture):
    definitions = {}
    for test in root.iterfind(".//{*}UnitTest"):
        method = test.find("{*}TestMethod")
        key = test.get("id")
        require(key and key not in definitions and method is not None, "Invalid TRX definition")
        definitions[key] = method
    expected = set(markers(ticket))
    found, count = set(), 0
    rows = list(root.iterfind(".//{*}UnitTestResult"))
    for row in rows:
        method = definitions.get(row.get("testId"))
        require(row.get("outcome") == "Passed" and method is not None, "Missing or non-passing test")
        require(method.get("className", "").split(".")[-1] == fixture, "Unrelated fixture")
        name = method.get("name", "").split("(")[0]
        matches = [m for m in expected if name.startswith(m) and len(name) > len(m)]
        require(len(matches) == 1, "Unrelated test method")
        found.add(matches[0])
        count += 1
    require(found == expected, "Need distinct journey and rejection tests")
    return count


def browser(report, ticket, spec_file, projects):
    require(report.get("errors") == [], "Playwright reported errors")
    tags = {"@" + ticket + "-" + kind for kind in ("journey", "control")}
    expected = {(project, tag) for project in projects for tag in tags}
    seen, count = set(), 0

    def walk(group):
        nonlocal count
        for spec in group.get("specs", []):
            require(spec["file"].replace("\\", "/") == spec_file, "Unexpected spec file")
            chosen = tags.intersection(spec["title"].split())
            require(len(chosen) == 1, "Use a distinct title tag for each assertion group")
            for test in spec["tests"]:
                results = test["results"]
                require(test["expectedStatus"] == "passed" and test["status"] == "expected"
                        and len(results) == 1 and results[0]["status"] == "passed" and results[0]["retry"] == 0,
                        "Skipped, failed or retried browser test")
                seen.add((test["projectName"], next(iter(chosen))))
                count += 1
        for suite in group.get("suites", []):
            walk(suite)
    walk(report)
    require(expected and seen == expected, "Need both tagged tests in every pinned browser project")
    return count


def execute(kind, ticket, config, test, projects):
    validate(kind, ticket, config, test, projects)
    root = Path.cwd().resolve()
    for name in (test, config):
        path = root / name
        require(path.resolve() == path and path.is_file(), "Missing or redirected target: " + name)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(
        ("PLAYWRIGHT_JSON_OUTPUT", "PDF_", "FBO_", "AZURE_", "CODEX_", "LINEAR_", "GITHUB_"))}
    with tempfile.TemporaryDirectory() as tmp:
        if kind == "dotnet":
            fixture = PurePosixPath(test).name.split(".")[0]
            source = (root / test).read_text(encoding="utf-8-sig")
            require(all(re.search(r"\b" + re.escape(m) + r"\w+\s*\(", source) for m in markers(ticket)),
                    "Ticket pair missing from owned fixture: " + test)
            selector = "|".join("FullyQualifiedName~." + fixture + "." + prefix for prefix in markers(ticket))
            subprocess.run(["dotnet", "test", config, "--nologo", "--filter", selector,
                            "--environment", "APPDATA=" + tmp, "--logger", "trx;LogFileName=report.trx",
                            "--results-directory", tmp], env=env, check=True)
            return trx(ET.parse(Path(tmp) / "report.trx").getroot(), ticket, fixture)
        folder = (root / config).parent
        cli = next((p / "node_modules/@playwright/test/cli.js" for p in [folder, *folder.parents]
                    if p.is_relative_to(root) and (p / "node_modules/@playwright/test/cli.js").is_file()), None)
        require(cli is not None, "Install the locked Playwright dependencies")
        result = subprocess.run(["node", str(cli), "test", "--config", config, "--reporter=json",
                                 "--output", tmp, "--forbid-only", "--retries=0",
                                 *["--project=" + p for p in projects],
                                 "--grep", r"(?:^|\s)@" + ticket + r"-(?:journey|control)(?=\s|$)",
                                 re.escape(PurePosixPath(test).name) + "$"],
                                env=env, check=True, stdout=subprocess.PIPE)
        return browser(json.loads(result.stdout), ticket, (root / test).relative_to(folder).as_posix(), projects)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", required=True)
    for key in ("kind", "ticket", "config"):
        parser.add_argument(key)
    parser.add_argument("projects", nargs="*")
    args = parser.parse_intermixed_args()
    try:
        print(args.ticket, execute(**vars(args)), "tests passed")
    except (ValueError, KeyError, TypeError, OSError, ET.ParseError, subprocess.CalledProcessError) as exc:
        print("Evidence failed:", exc, file=sys.stderr)
        sys.exit(1)
