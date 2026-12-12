#!/usr/bin/env python3
"""Measure a PR's real size before review, so an oversized one is split instead of looping.

  engine-pr-size.sh <owner/repo> <pr number> [--config .engine/config.yaml] [--run <run.yaml>]
  engine-pr-size.sh --base <ref> [--head HEAD] [--config .engine/config.yaml] [--run <run.yaml>]

The first form reads the PR's files from GitHub (`gh api`, read-only). The second reads
`git diff --numstat` from the merge base of <ref> and --head, so a builder can run it before
pushing and a repo with no CI can run it at all; there --config and --run are read relative to
the repo root. A file's size is its changed lines, added plus deleted; a rename counts only its
edits. Each file gets one class, the first that fits:

  generated    matches codebase.file_lines_ignore (lock files, snapshots, minified, *.generated.*)
  fixture      a folder named fixtures, fixture, __fixtures__, __snapshots__ or testdata
  test         a folder named test, tests, __tests__ or *.Tests (any case), or a code file named like
               test_*.py, *_test.*, *.test.*, *.spec.*, *_spec.*, *.e2e-spec.*, *Test.cs, *Tests.cs, conftest.py,
               or *_helper.rb under spec (a spec or e2e folder alone is not enough: it often holds code;
               a data file such as openapi.spec.yaml is code)
  translation  .po .pot .xlf .xliff .arb anywhere; data files (.json .yaml .yml .properties .ftl .strings
               .resx) in a folder named locale, locales, i18n, l10n, translations or lang; a name like
               fr.json or fr-CA.yaml in a folder named messages; anywhere, a common language code with a
               region or script, as fr-CA, es-419, zh_Hant (env-QA.yaml or app-Prod.json is code)
  docs         .md .mdx .rst .adoc .txt, or a folder named docs or doc
  code         everything else

cut.not_counted lists what the limit ignores: class names, or glob patterns (a pattern with a
slash matches the whole path, one without the file name). The default ignores test, fixture,
generated and translation; docs count, since in some repos (this engine's) docs are the work.
The limit is cut.pr_lines_max (default 600); 0 turns the check off.

Output: one JSON line {"verdict": "within" | "over" | "off", "counted", "limit", "classes":
{class: {"files", "lines"}}, "top": [{"path", "lines", "class", "counted"}], "source"}.
Exit 0 within the limit (or off), 22 over it (split the ticket, skills/builder-ticket step 3),
2 bad input or the diff could not be read (also when GitHub lists fewer files than the PR changed: it
stops at 3000; use --base then). Read-only.

In CI (templates/ci/engine-checks.yml, job engine-pr-size) a PR over the limit stays red. A body line
`Size exception: <link>` only adds a notice, since any author can write it. The owner's exception is
the owner merging past the red check, with the yes recorded at that link.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine_config import load_merged  # noqa: E402
from engine_file_size import DEFAULT_IGNORE, git, ignored  # noqa: E402

DEFAULT_MAX = 600
DEFAULT_NOT_COUNTED = ["test", "fixture", "generated", "translation"]
CLASSES = ("code", "docs", "test", "fixture", "generated", "translation")
TOP = 5

_FIXTURE_DIRS = {"fixtures", "fixture", "__fixtures__", "__snapshots__", "testdata"}
_TEST_DIRS = {"test", "tests", "__tests__"}
# a test name counts only on a code file, so api/openapi.spec.yaml or payroll_spec.yaml stay code
_CODE_EXT = r"(py|rb|go|js|jsx|mjs|cjs|ts|tsx|mts|cts|java|kt|kts|scala|groovy|cs|fs|vb|php|rs|swift|dart|ex|exs|c|cc|cpp|m|mm|lua|vue|svelte)"
_TEST_NAME = re.compile(rf"^test_.*\.py$|.*_(test|spec)\.{_CODE_EXT}$|.*\.(test|spec|e2e-spec)\.{_CODE_EXT}$"
                        r"|.*Tests?\.cs$|^conftest\.py$")
_TRANSLATION_DIRS = {"locale", "locales", "i18n", "l10n", "translations", "lang"}
_TRANSLATION_EXT = (".po", ".pot", ".xlf", ".xliff", ".arb")
_TRANSLATION_DATA = (".json", ".yaml", ".yml", ".properties", ".ftl", ".strings", ".resx")
# Common ISO 639-1 languages. A locale name outside a locale folder needs one of them plus a region
# (FR, 419) or a script (Hant); in a messages folder it needs one of them. So app-Prod.json, env-QA.yaml,
# db-QA.yaml and messages/ci.yml stay code. EU and UN are not countries (deploy/eu-EU.yml stays code)
_LANGS = set("en fr es de it pt nl sv da no nb fi pl cs ru uk tr ar he hi zh ja ko vi th id ms el hu ro bg "
             "hr sr sk sl lt lv et ga cy ca eu gl fa ur bn ta te".split())
_LOCALE_NAME = re.compile(r"^([a-z]{2})(?:[-_]([A-Z]{2}|[a-z]{2}|[0-9]{3}|Hans|Hant|Latn|Cyrl|Arab|Deva))?\.(json|ya?ml)$")
_LOCALE_ANYWHERE = re.compile(r"^([a-z]{2})[-_]([A-Z]{2}|[0-9]{3}|Hans|Hant|Latn|Cyrl|Arab|Deva)\.(json|ya?ml)$")


def _locale(pattern: re.Pattern, name: str) -> bool:
    m = pattern.match(name)
    return bool(m) and m.group(1) in _LANGS and m.group(2) not in ("EU", "UN")


_DOC_EXT = (".md", ".mdx", ".rst", ".adoc", ".txt")


def classify(path: str, generated: list[str]) -> str:
    dirs = set(path.split("/")[:-1])
    low = {d.lower() for d in dirs}
    name = os.path.basename(path)
    if ignored(path, generated):
        return "generated"
    if dirs & _FIXTURE_DIRS:
        return "fixture"
    if (low & _TEST_DIRS or any(d.endswith(".tests") for d in low) or _TEST_NAME.match(name)
            or ("spec" in dirs and name.endswith("_helper.rb"))):
        return "test"
    if (name.endswith(_TRANSLATION_EXT) or (dirs & _TRANSLATION_DIRS and name.lower().endswith(_TRANSLATION_DATA))
            or _locale(_LOCALE_ANYWHERE, name) or ("messages" in dirs and _locale(_LOCALE_NAME, name))):
        return "translation"
    if name.lower().endswith(_DOC_EXT) or dirs & {"docs", "doc"}:
        return "docs"
    return "code"


def settings(cfg: dict) -> tuple[int, list[str], list[str]]:
    """(limit, not_counted, generated patterns) from the merged config; a bad value is a ValueError."""
    cut = cfg.get("cut") or {}
    limit = cut.get("pr_lines_max", DEFAULT_MAX)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        raise ValueError("cut.pr_lines_max must be a whole number, 0 (off) or more")
    not_counted = cut.get("not_counted", DEFAULT_NOT_COUNTED)
    generated = (cfg.get("codebase") or {}).get("file_lines_ignore", DEFAULT_IGNORE)
    for key, value in (("cut.not_counted", not_counted), ("codebase.file_lines_ignore", generated)):
        if not isinstance(value, list) or not all(isinstance(p, str) for p in value):
            raise ValueError(f"{key} must be a list of names or glob patterns")
    return limit, not_counted, generated


def measure(files: list[tuple[str, int]], cfg: dict) -> dict:
    """Size a diff given as (path, changed lines) rows. Pure: merge-check calls it too."""
    limit, not_counted, generated = settings(cfg)
    patterns = [p for p in not_counted if p not in CLASSES]
    classes = {c: {"files": 0, "lines": 0} for c in CLASSES}
    rows = []
    for path, lines in files:
        cls = classify(path, generated)
        counted = cls not in not_counted and not ignored(path, patterns)
        classes[cls]["files"] += 1
        classes[cls]["lines"] += lines
        rows.append({"path": path, "lines": lines, "class": cls, "counted": counted})
    total = sum(r["lines"] for r in rows if r["counted"])
    verdict = "off" if limit == 0 else "over" if total > limit else "within"
    rows.sort(key=lambda r: (-r["lines"], r["path"]))
    return {"verdict": verdict, "counted": total, "limit": limit,
            "classes": {c: v for c, v in classes.items() if v["files"]}, "top": rows[:TOP]}


def local_files(base: str, head: str) -> tuple[list[tuple[str, int]], str]:
    try:
        merge_base = git("merge-base", base, head).strip()
    except OSError as exc:
        raise OSError(f"{exc}; fetch the base and pass it as origin/<branch>") from exc
    fields = git("diff", "--numstat", "-z", "-M", merge_base, head).split("\0")
    out, i = [], 0
    while i < len(fields) and fields[i]:
        added, deleted, path = fields[i].split("\t", 2)
        if not path:  # a rename: the old and new paths follow as their own fields
            path, i = fields[i + 2], i + 2
        lines = 0 if added == "-" else int(added) + int(deleted)  # "-" is a binary file
        out.append((path, lines))
        i += 1
    return out, f"base {merge_base[:7]}, head {git('rev-parse', '--short', head).strip()}"


def github_rows(listed: list[dict]) -> list[tuple[str, int]]:
    """(path, changed lines) from GitHub's pulls/<n>/files entries."""
    return [(f.get("filename", ""), int(f.get("additions") or 0) + int(f.get("deletions") or 0)) for f in listed]


def complete(listed: list[dict], pr: dict) -> list[dict]:
    """The listed files, or a RuntimeError when GitHub listed fewer than the PR changed (it stops at 3000)."""
    if len(listed) < int(pr["changed_files"]):
        raise RuntimeError(f"GitHub listed {len(listed)} of the PR's {pr['changed_files']} changed files; "
                           "measure it locally with --base")
    return listed


def pr_files(repo: str, number: int, fetch=None) -> list[tuple[str, int]]:
    from engine_merge_check import gh_fetch, pages  # here, not at the top: merge-check imports this module
    fetch = fetch or gh_fetch
    return github_rows(complete(pages(fetch, f"repos/{repo}/pulls/{number}/files"),
                                fetch(f"repos/{repo}/pulls/{number}")))


def main(argv: list[str], fetch=None) -> int:
    ap = argparse.ArgumentParser(prog="engine-pr-size.sh", description=__doc__.splitlines()[0])
    ap.add_argument("pr", nargs="*", help="<owner/repo> <pr number>")
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--config", default=".engine/config.yaml")
    ap.add_argument("--run")
    args = ap.parse_args(argv)
    try:
        if bool(args.base) == bool(args.pr) or (args.pr and (len(args.pr) != 2 or "/" not in args.pr[0]
                                                           or not args.pr[1].isdigit())):
            raise ValueError("give <owner/repo> <pr number>, or --base <ref>, not both")
        top = git("rev-parse", "--show-toplevel").strip() if args.base else "."
        run = os.path.join(top, args.run) if args.run else None
        if run and not os.path.isfile(run):
            raise ValueError(f"no such run file: {args.run}")
        cfg = load_merged(os.path.join(top, args.config), run)
        if args.base:
            files, source = local_files(args.base, args.head)
        else:
            files, source = pr_files(args.pr[0], int(args.pr[1]), fetch), f"pr {args.pr[1]}"
        result = {**measure(files, cfg), "source": source}
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(json.dumps({"verdict": "error", "reason": str(exc)}))
        return 2
    print(json.dumps(result))
    return 22 if result["verdict"] == "over" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
