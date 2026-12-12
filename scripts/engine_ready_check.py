#!/usr/bin/env python3
"""Check one Linear issue against the issue standard and say agent-ready or agent-blocked.

  engine-ready-check.sh <issue.json | issue.md> [--labels a,b] [--priority N] [--milestone NAME]
                        [--json] [--comment [--lead NAME]] [--claimed] [--run <run.yaml>] [--config FILE]

The team config is --config, else the one beside --run, else .engine/config.yaml in the current
folder; whichever is used must exist (exit 2), so team label names and design.source are never
silently replaced by the defaults.

<issue.json> is the issue as Linear's connector returns it, saved to a scratch file outside
the repo: `identifier`, `description`, `labels`, `priority` and `projectMilestone` (or
`milestone`) are read; other keys are ignored. <issue.md> is the description alone, with the
labels, priority and milestone given as flags. Rules: skills/issue-standard.

Every issue (a `checkpoint` issue is exempt):
  goal, acceptance, done-check     the top half of templates/linear/ISSUE.md, filled in
  loop, loop-<field>               the ## Loop section with Type, Repo, Scope fence, Verify,
                                   Design and Hard stops
  A feature root issue (`Type: root`) needs ## Spec in place of the done check, only Type,
  Repo and Hard stops in its Loop, and no milestone: it is cut into a project, never built.
  loop-scope-fence                 the Scope fence names no file or folder, or the whole repo
  hard-stop                        Hard stops is not `none`: not for an autonomous agent
  type-label                       Type ui or bug without its label, or the label without the Type
  priority                         set, and not "No priority"
  milestone                        set, unless the issue is a root, or the description carries
                                   an `Intake:` line or a Folded line with `milestone none: intake`
UI issues (Type ui or label `ui`), in ## Prototype vs actual, by design.source:
  prototype, screenshot, spec-json, e2e-workflow   po: from the PO; designer: drawn by the engine;
                                                   off: not required (UI builds to the spec text)
Bug issues (Type bug or label `bug`), in ## Reproduction:
  repro-steps, expected, actual, reproduced, failing-test, evals

A part that still holds a template placeholder (`<...>`) counts as missing; angle brackets in
code spans, generics (List<T>), routes (/<id>/) and comparisons (a < b) do not. Bold keys
(`**Type:** ui`) and trailing hard breaks are read as plain ones. Each finding
names who supplies it: `po`, `engine` (the planner or a verifier thread) or `owner`.

Output: one `missing <part> (<who>): <fix>` line per finding, then always a summary:

  engine-ready-check: <issue> agent-ready | agent-blocked, <n> missing | exempt: checkpoint
                    | root-ready (a complete root issue: cut it, never claim it; no label added)

--json prints one JSON object instead (verdict, missing, labels to add and remove).
owner-ready: the issue carries agent-ready and agent-blocked together. Only a person makes that
pair (the engine never does): the owner reviewed a blocked issue and said build it. The verdict is
owner-ready, exit 0, the missing parts still listed, and both labels stay until the dispatch
claim removes them in one update (with --claimed: remove both). So every later check gives the
same answer until then.
Exit 2 also when a tier a role runs on has no model id in models.tiers for a platform in
models.platforms: no ticket is checked until it has one (an empty "" from a v1.0 config counts as
unset, so the engine default applies).
--claimed: the ticket is already claimed by a run; a pass then only removes agent-blocked and
never adds agent-ready.
--comment prints the Linear comment that asks for the missing parts instead, tagging the
Linear display names (@handles) in issues.po, else --lead (the project lead); exit 2 when the PO has parts
to supply and neither is set.
Label names come from issues.labels in the config. Exit 0 ready or exempt, 1 blocked,
2 bad input (including an issue shape it cannot read). Read-only: the caller sets the labels
and posts the comment.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine_config import load_merged, tier_problems  # noqa: E402

TYPES = ("feature", "ui", "bug", "chore", "root")
ROOT_FIELDS = ("type", "repo", "hard stops")       # a root issue is cut, never built: no fence, verify or design
LOOP_FIELDS = (
    ("type", "Type", "one of feature, ui, bug, chore"),
    ("repo", "Repo", "the repo and its base branch"),
    ("scope fence", "Scope fence", "the files or folders it may touch"),
    ("verify", "Verify", "V0 with its reason, V1, V2 or V3"),
    ("design", "Design", "none, architect, arena or interrogate, with why"),
    ("hard stops", "Hard stops", "`none`, or which of the six applies"),
)
PRIORITY_NAMES = {"urgent": 1, "high": 2, "medium": 3, "normal": 3, "low": 4}
# A template placeholder: <words> not glued to a word or a slash (List<Item>, /<id>/), not a
# comparison (a < b), not an HTML tag or an autolink. Code spans and fences are removed first.
PLACEHOLDER = re.compile(r"(?<![\w/\\])<(?![\s/=])(?!https?:|mailto:)([^<>\n]*?[^\s<>])>", re.I)
PLACEHOLDER_WORD = re.compile(r"^[a-z][a-z0-9_/-]*$")   # <link>, <n>, <sha>, <owner/repo>
URL = re.compile(r"https?://\S+|\]\([^)\s]+\)")
CODE = re.compile(r"```.*?```|`[^`\n]*`", re.S)
EMPHASIS = re.compile(r"^(?:\*\*|__|\*|_|`)+|(?:\*\*|__|\*|_|`)+$")
LINK = re.compile(r"https?://\S+|\]\([^)\s]+\)")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?(\S.*)$")
VERSION = re.compile(r"\bversion\s*[:#]?\s*\w\S*|\bv\d+(?:\.\d+)*\b", re.I)
UNFILLED_LINE = re.compile(r"^\s*(?:[-*+]|\d+[.)])?\s*(?:\[[ xX]\]\s*)?(?:tbd|tba|todo|\.\.\.|…|\?+)\s*\.?\s*$", re.I)


def filled(text: str | None) -> bool:
    """True when the text has content and no template placeholder."""
    if text is None:
        return False
    body = re.sub(r"<!--.*?-->", "", text, flags=re.S).strip()
    if not body or any(UNFILLED_LINE.match(line) for line in body.splitlines()):
        return False
    body = CODE.sub("", body).replace("\\<", "<").replace("\\>", ">")   # Linear may escape brackets
    return not any(is_placeholder(m.group(1)) for m in PLACEHOLDER.finditer(body))


HTML_ELEMENTS = frozenset("""a abbr article aside audio b body br button canvas caption code dialog div dl dt dd em
fieldset figure footer form h1 h2 h3 h4 h5 h6 head header hr html i iframe img input label legend li main menu
nav ol optgroup option output p picture pre progress script section select slot source span strong summary
svg table tbody td template textarea tfoot th thead title tr u ul video kbd sub sup details em user""".split())


def is_placeholder(inner: str) -> bool:
    """Template wording: a lower-case word (<link>, <owner/repo>) or words with spaces or `|`.
    A component, key or address (<ExportButton />, <Enter>, <team-address@>) is content."""
    if re.fullmatch(r"\s*(?:\.\.\.|…)\s*", inner):                 # a literal <...>
        return True
    if inner.endswith("/") or "@" in inner:
        return False
    if re.match(r"^[a-z][\w-]*\s+[\w-]+\s*=", inner, re.I):     # a tag with attributes: <linear-image src="...">
        return False
    if inner.lower() in HTML_ELEMENTS:                           # <select>, <dialog>: an element named in prose
        return False
    if " " in inner or "|" in inner:
        return True
    return bool(PLACEHOLDER_WORD.match(inner))


def clean(value: str) -> str:
    """A value as written, without markdown emphasis or a trailing hard break."""
    return EMPHASIS.sub("", value.strip().rstrip("\\").strip()).strip()


def sections(description: str) -> dict[str, str]:
    """Split markdown into `## Heading` sections, keyed by lower-case heading text."""
    out: dict[str, str] = {}
    name, buf, fence = None, [], False
    for line in description.splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
        m = None if fence else re.match(r"^##\s+(.+?)\s*#*\s*$", line)
        if m:
            if name is not None:
                out.setdefault(name, "\n".join(buf).strip())
            name, buf = m.group(1).strip().lower(), []
        elif name is not None:
            buf.append(line)
    if name is not None:
        out.setdefault(name, "\n".join(buf).strip())
    return out


def field(section: str, key: str) -> str | None:
    """The value of a `Key: value` line, plus any list lines right under it; None if absent."""
    lines = section.splitlines()
    for i, line in enumerate(lines):
        m = re.match(rf"^\s*(?:[-*]\s+)?(?:\*\*|__)?{re.escape(key)}(?:\*\*|__)?\s*:(.*)$", line, re.I)
        if not m:
            continue
        value = [clean(m.group(1))]
        rest, started = lines[i + 1:], False
        # A bulleted key (`- Type: ui`) owns only the list lines nested deeper than itself;
        # the next bullet is the next key.
        bullet_indent = len(line) - len(line.lstrip()) if re.match(r"^\s*[-*]\s+", line) else None
        for j, nxt in enumerate(rest):
            if bullet_indent is not None and nxt.strip() and len(nxt) - len(nxt.lstrip()) <= bullet_indent:
                break
            if not nxt.strip():
                # Linear stores a paragraph and the list under it as separate blocks: a blank line
                # before the first item, or between items, does not end the value.
                following = next((n for n in rest[j + 1:] if n.strip()), "")
                if LIST_ITEM.match(following) and (started or not value[0]):
                    continue
                break
            if LIST_ITEM.match(nxt) or (started and nxt.startswith("   ")):
                started = True
                value.append(clean(nxt))
            else:
                break
        return "\n".join(v for v in value if v)
    return None


def list_items(text: str) -> list[str]:
    return [m.group(1) for m in (LIST_ITEM.match(l) for l in text.splitlines()) if m]


def label_names(raw: Any) -> list[str]:
    if isinstance(raw, dict):
        raw = raw.get("nodes") or raw.get("labels") or []
    if isinstance(raw, str):
        raw = raw.split(",")
    names = []
    for item in raw or []:
        name = item.get("name") if isinstance(item, dict) else item
        if isinstance(name, str) and name.strip():
            names.append(name.strip().lower())
    return names


def priority_value(raw: Any) -> int:
    if isinstance(raw, dict):
        raw = raw.get("value", raw.get("name"))
    if isinstance(raw, bool) or raw is None:
        return 0
    if isinstance(raw, (int, float)):
        return int(raw) if 1 <= int(raw) <= 4 else 0
    text = str(raw).strip().lower()
    if text.isdigit():
        return priority_value(int(text))
    return PRIORITY_NAMES.get(text, 0)


def milestone_name(raw: Any) -> str:
    if isinstance(raw, dict):
        raw = raw.get("name")
    return raw.strip() if isinstance(raw, str) else ""


HARD_STOPS_NONE = ("none", "no", "nil", "n/a")


NOT_NONE = re.compile(r"\b(?:yes|except|but|apart|other than|[1-6])\b", re.I)


def no_hard_stop(value: str) -> bool:
    """True for `none`, `no`, `all six no`, `none (all six checked)`, or a list whose every item
    says no. False when any part names a stop: `no, except 2`, `all no but 4`, an item with yes."""
    lines = [l for l in value.splitlines() if l.strip()]
    items = [m.group(1) for m in (LIST_ITEM.match(l) for l in lines) if m]
    head = " ".join(l for l in lines if not LIST_ITEM.match(l))
    if items:
        if NOT_NONE.search(head):
            return False
        # An item says no only when its answer (after the last colon, or the whole item) is no:
        # quoting a stop's own text ("no answer can be recommended") is naming it.
        answers = [clean(it.rsplit(":", 1)[-1]).lower().rstrip(".") for it in items]
        return all(a in HARD_STOPS_NONE for a in answers)
    # A closed set, with at most a parenthetical after it that names no stop: any other text may.
    if any(NOT_NONE.search(p) for p in re.findall(r"\(([^)]*)\)", head)):
        return False
    text = re.sub(r"\([^)]*\)", " ", clean(head).lower())
    text = " ".join(re.sub(r"[.;,!]", " ", text).split())
    return text in HARD_STOPS_NONE or text in ("all no", "all six no", "all six are no", "none apply")


OWNER_LINE = re.compile(r"(?mi)^[\s>*_-]*Owner ready\b[^\n]*:")


def check(issue: dict, labels_cfg: dict, design_source: str = "po") -> tuple[str, list[tuple[str, str, str]]]:
    """Return (verdict, findings); a finding is (part, who, fix)."""
    labels = issue["labels"]
    if "checkpoint" in labels:
        return "exempt", []
    desc = issue["description"]
    secs = sections(desc)
    miss: list[tuple[str, str, str]] = []

    def need(ok: bool, part: str, who: str, fix: str) -> None:
        if not ok:
            miss.append((part, who, fix))

    def need_section(name: str, part: str, who: str, what: str, items: bool = False) -> None:
        body = secs.get(name.lower())
        if body is None:
            miss.append((part, who, f"add ## {name}: {what}"))
        elif not filled(body):
            miss.append((part, who, f"## {name} is empty or still holds a template placeholder: {what}"))
        elif items and not list_items(body):
            miss.append((part, who, f"## {name} needs one bullet per item: {what}"))

    need_section("Goal", "goal", "po", "what the user can do when this is done, and who they are")
    need_section("Acceptance criteria", "acceptance", "po",
                 "one checkable behaviour per line, error and permission cases included", items=True)
    loop = secs.get("loop")
    kind = (field(loop, "Type") or "").lower() if loop is not None else ""
    issue["kind"] = kind
    if kind == "root":
        need_section("Spec", "spec", "po", "the feature spec, or a link to it")
    else:
        need_section("Done check", "done-check", "engine", "the command, test or drive that passes or fails")

    if loop is None:
        need(False, "loop", "engine", "add the ## Loop section from templates/linear/ISSUE.md")
    else:
        for key, name, what in LOOP_FIELDS:
            if kind == "root" and key not in ROOT_FIELDS:
                continue
            need(filled(field(loop, name)), f"loop-{key.replace(' ', '-')}", "engine", f"fill `{name}:` in ## Loop: {what}")
        if filled(kind) and kind not in TYPES:
            miss.append(("loop-type", "engine", f"`Type: {kind}` is not one of {', '.join(TYPES)}"))
        if kind != "root" and filled(field(loop, "Scope fence")):
            from engine_fence_check import fence_problem   # here: that module imports this one
            problem = fence_problem(desc)[0]
            if problem:
                miss.append(("loop-scope-fence", "engine", problem))
        stops = field(loop, "Hard stops") or ""
        if filled(stops) and not no_hard_stop(stops):
            miss.append(("hard-stop", "owner", f"hard stop applies ({stops}): a developer's session or a person takes it, not an autonomous agent"))

    ui_label, bug_label = labels_cfg["ui"] in labels, labels_cfg["bug"] in labels
    if kind == "ui" and not ui_label:
        miss.append(("type-label", "engine", f"Type is ui: add the `{labels_cfg['ui']}` label"))
    if kind == "bug" and not bug_label:
        miss.append(("type-label", "engine", f"Type is bug: add the `{labels_cfg['bug']}` label"))
    if kind in TYPES and kind != "ui" and ui_label:
        miss.append(("type-label", "engine", f"`{labels_cfg['ui']}` label but Type is {kind}: set Type: ui or drop the label"))
    if kind in TYPES and kind != "bug" and bug_label:
        miss.append(("type-label", "engine", f"`{labels_cfg['bug']}` label but Type is {kind}: set Type: bug or drop the label"))

    need(issue["priority"] > 0, "priority", "engine", "set the Linear priority (Urgent, High, Medium or Low)")
    intake = re.search(r"^\s*(?:\*\*|__)?Intake(?:\*\*|__)?\s*:", desc, re.I | re.M) or \
        re.search(r"milestone none: intake", desc, re.I)
    need(bool(issue["milestone"]) or bool(intake) or kind == "root", "milestone", "engine", "place the issue in its Linear milestone")

    if (kind == "ui" or ui_label) and design_source != "off":
        # design.source off: UI tickets build to the spec text. designer: the engine draws them.
        who, by = ("engine", " (the designer draws it: skills/design-step)") if design_source == "designer" else ("po", "")
        pva = secs.get("prototype vs actual") or ""
        proto = field(pva, "Prototype") or ""
        need(filled(proto) and bool(LINK.search(proto)) and bool(VERSION.search(URL.sub(" ", proto))), "prototype", who,
             "## Prototype vs actual needs `Prototype:` with the prototype's link and its version" + by)
        shots = []
        rows = [r for r in pva.splitlines() if r.strip().startswith("|") and not re.match(r"^\s*\|[\s:|-]+\|\s*$", r)]
        for row in rows[1:]:
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            if len(cells) >= 2 and filled(cells[1]) and LINK.search(cells[1]):
                shots.append(row)
        need(bool(shots), "screenshot", who, "one screenshot per screen, state and width in the Prototype column" + by)
        spec = field(pva, "Spec JSON")
        has_fence = re.search(r"```json\s*\n\s*[\[{]", pva, re.I)
        need((filled(spec) and bool(LINK.search(spec or ""))) or bool(has_fence), "spec-json", who,
             "`Spec JSON:` with a link to the attached file, or a fenced json block in the section" + by)
        need(filled(field(pva, "E2E workflow")), "e2e-workflow", who,
             "`E2E workflow:` with the user's path step by step, or the test file it becomes" + by)

    if kind == "bug" or bug_label:
        rep = secs.get("reproduction") or ""
        steps = field(rep, "Steps") or ""
        need(bool(list_items(steps)) and filled(steps), "repro-steps", "po", "## Reproduction needs `Steps:` as numbered steps")
        need(filled(field(rep, "Expected")), "expected", "po", "`Expected:` what should happen")
        need(filled(field(rep, "Actual")), "actual", "po", "`Actual:` what happens instead")
        done = field(rep, "Reproduced") or ""
        plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", done)          # [abc1234](commit link) -> abc1234
        plain = re.sub(r"[`*_]", "", URL.sub(" ", plain))
        need(filled(done) and bool(re.match(r"\s*twice at [0-9a-f]{7,40}\b", plain, re.I)), "reproduced", "engine",
             "reproduce twice through the real app (skills/verify-ticket step 3) and write `Reproduced: twice at <sha> ...`")
        need(filled(field(rep, "Failing test")), "failing-test", "engine", "`Failing test:` the test that fails now and passes after the fix")
        need(filled(field(rep, "Evals")), "evals", "engine", "`Evals:` the eval case, or `n/a: <why>`")

    return ("agent-blocked" if miss else "agent-ready"), miss


def comment(issue_id: str, miss: list[tuple[str, str, str]], po: list[str], kind: str = "", claimed: bool = False) -> str:
    groups = {"po": [], "owner": [], "engine": []}
    for part, who, fix in miss:
        groups[who].append(f"- {part}: {fix}")
    cc = " ".join(f"@{p.lstrip('@')}" for p in po)
    out = [f"**Not ready for an agent: {issue_id}** · {len(miss)} missing"]
    if groups["po"]:
        out += ["", f"**Needs from the PO** ({cc})", *groups["po"]]
    if groups["owner"]:
        out += ["", "**Needs a person**", *groups["owner"]]
    if groups["engine"]:
        out += ["", "**The engine is adding**", *groups["engine"]]
    after = ("marks it root-ready, and the run cuts it into a project" if kind == "root"
             else "removes agent-blocked, and the run picks the ticket up again" if claimed
             else "swaps agent-blocked for agent-ready")
    out += ["", f"Nothing is guessed in their place. When the parts are added, the next ready check {after}."]
    return "\n".join(out)


def load_issue(path: str, args: argparse.Namespace) -> dict:
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if path.lower().endswith(".json"):
        data = json.loads(text)
        if isinstance(data, dict) and isinstance(data.get("issue"), dict):
            data = data["issue"]
        if not isinstance(data, dict):
            raise ValueError(f"{path}: expected one issue object")
        raw = {
            "id": data.get("identifier") or data.get("id") or "issue",
            "description": data.get("description") or "",
            "labels": label_names(data.get("labels")),
            "priority": priority_value(data.get("priority")),
            "milestone": milestone_name(data.get("projectMilestone") or data.get("milestone")),
        }
    else:
        raw = {"id": os.path.splitext(os.path.basename(path))[0], "description": text,
               "labels": [], "priority": 0, "milestone": ""}
    if args.labels is not None:
        raw["labels"] = label_names(args.labels)
    if args.priority is not None:
        raw["priority"] = priority_value(args.priority)
    if args.milestone is not None:
        raw["milestone"] = args.milestone.strip()
    return raw


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="engine-ready-check.sh", description=__doc__.splitlines()[0])
    ap.add_argument("issue")
    ap.add_argument("--labels", default=None)
    ap.add_argument("--priority", default=None)
    ap.add_argument("--milestone", default=None)
    out = ap.add_mutually_exclusive_group()
    out.add_argument("--json", action="store_true")
    out.add_argument("--comment", action="store_true")
    ap.add_argument("--config", default=None)
    ap.add_argument("--lead", default=None)
    ap.add_argument("--claimed", action="store_true")
    ap.add_argument("--run", default=None)
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return 2
    try:
        if args.run and not os.path.isfile(args.run):
            raise OSError(f"--run {args.run}: no such file")
        config = args.config
        if config is None and args.run:
            # The team config sits beside the runs folder: .engine/runs/<slug>/run.yaml -> .engine/config.yaml
            config = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(args.run)))), "config.yaml")
            if not os.path.isfile(config):
                raise OSError(f"no team config at {config}; pass --config")
        if config is None:
            config = ".engine/config.yaml"
            if not os.path.isfile(config):
                raise OSError("no .engine/config.yaml here: run from the product repo root, or pass --run or --config")
        elif not os.path.isfile(config):
            raise OSError(f"--config {config}: no such file")
        cfg = load_merged(config, args.run)
        issue = load_issue(args.issue, args)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        print(f"engine-ready-check: {exc}", file=sys.stderr)
        return 2
    tiers = tier_problems(cfg)
    if tiers:
        # Loud on purpose: a ready ticket in a run with no model ids would be dispatched on whatever
        # model the platform picks, and the model split would be silently lost.
        for line in tiers:
            print(f"engine-ready-check: config: {line}", file=sys.stderr)
        print("engine-ready-check: no ticket is checked until every tier has a model id", file=sys.stderr)
        return 2
    issues_cfg, design_cfg = cfg.get("issues") or {}, cfg.get("design") or {}
    labels_cfg = issues_cfg.get("labels") or {} if isinstance(issues_cfg, dict) else None
    if not isinstance(issues_cfg, dict) or not isinstance(design_cfg, dict) or not isinstance(labels_cfg, dict):
        print("engine-ready-check: config: issues, issues.labels and design must be maps", file=sys.stderr)
        return 2
    names = {"ready": "agent-ready", "blocked": "agent-blocked", "ui": "ui", "bug": "bug"}
    names.update({k: str(v).lower() for k, v in labels_cfg.items() if v})
    raw_po = issues_cfg.get("po") or []
    raw_po = [raw_po] if isinstance(raw_po, str) else raw_po
    if not isinstance(raw_po, list):
        print("engine-ready-check: config: issues.po must be a list of Linear display names", file=sys.stderr)
        return 2
    po = [str(p) for p in raw_po if p] or ([args.lead] if args.lead else [])

    raw_source = design_cfg.get("source")
    # YAML reads a bare `off` as false: that is `off`, never the default.
    source = "off" if raw_source is False else str(raw_source or "po").lower()
    if source not in ("po", "designer", "off"):
        print(f"engine-ready-check: design.source {raw_source!r} is not po, designer or off", file=sys.stderr)
        return 2
    try:
        verdict, miss = check(issue, names, source)
    except Exception as exc:  # a shape the parser did not expect is bad input, never a verdict
        print(f"engine-ready-check: could not read the issue: {exc!r}", file=sys.stderr)
        return 2
    # The owner's override covers what a person supplies (the PO's parts) except the goal and the
    # acceptance criteria. A hard stop, and a part the engine supplies itself (Loop fields, a usable
    # fence), are never overridden either: no agent may
    # take a hard stop, and the scripts the run depends on cannot work without the Loop.
    both = names["ready"] in issue["labels"] and names["blocked"] in issue["labels"]
    # After the claim takes both labels off, the coordinator's `Owner ready <date>: ...` line on the
    # ticket carries the owner's yes, so a re-fold of a claimed ticket never blocks it again.
    both = both or bool(args.claimed and OWNER_LINE.search(issue["description"]))
    # Goal and acceptance criteria are what the builder builds and the verifier drives: without them
    # there is nothing to build to, so even the owner's yes cannot stand in for them.
    overridable = all(who == "po" and key not in ("goal", "acceptance") for key, who, _ in miss)
    owner_ready = (verdict not in ("agent-ready", "exempt") and issue.get("kind") != "root" and both and overridable)
    refused = verdict not in ("agent-ready", "exempt") and issue.get("kind") != "root" and both and not overridable
    if verdict == "exempt":
        add, remove = [], []
    elif owner_ready:
        # Both labels at once never come from the engine: the owner reviewed a blocked ticket and
        # added agent-ready. That is their yes to build it as it stands; the check never blocks it again.
        verdict = "owner-ready"
        # Both labels stay until the dispatch claim removes them in one update, so every later
        # check (each wake, the first-dispatch check) still sees the owner's yes.
        add, remove = [], ([names["blocked"], names["ready"]] if args.claimed else [])
    elif verdict == "agent-ready" and issue.get("kind") == "root":
        # A root is cut into a project, never built or claimed: it never carries agent-ready.
        verdict, add, remove = "root-ready", [], [names["ready"], names["blocked"]]
    elif verdict == "agent-ready" and args.claimed:
        # A ticket a run already claimed is never offered to other workers again.
        add, remove = [], [names["blocked"]]
    elif verdict == "agent-ready":
        add, remove = [names["ready"]], [names["blocked"]]
    else:
        add, remove = [names["blocked"]], [names["ready"]]
    if refused and not args.json and not args.comment:
        po_core = [p for p, who, _ in miss if who == "po" and p in ("goal", "acceptance")]
        kept = [p for p, who, _ in miss if who != "po"]
        if kept:
            print(f"engine-ready-check: the owner's agent-ready cannot override {', '.join(kept)}: "
                  "a hard stop or a part the engine supplies; the planner fixes the ticket", file=sys.stderr)
        if po_core:
            print(f"engine-ready-check: the owner's agent-ready cannot override {', '.join(po_core)}: "
                  "there is nothing to build or check without them; the PO writes them", file=sys.stderr)
    if args.json:
        print(json.dumps({
            "issue": issue["id"], "verdict": verdict,
            "missing": [{"part": p, "who": w, "fix": f} for p, w, f in miss],
            "labels": {"add": add, "remove": remove},
        }, indent=2))
    elif args.comment:
        if any(w == "po" for _, w, _ in miss) and not po and not owner_ready:
            print("engine-ready-check: no one to tag for the PO's parts: set issues.po or pass --lead <username>", file=sys.stderr)
            return 2
        if owner_ready:
            print(f"**Ready for an agent on the owner's word: {issue['id']}** · built as it stands; "
                  f"still missing by the issue standard: {', '.join(p for p, _, _ in miss)}")
        elif miss:
            print(comment(issue["id"], miss, po, issue.get("kind", ""), args.claimed))
        elif verdict == "root-ready":
            print(f"**Root issue complete: {issue['id']}** · it is cut into a project, never claimed by a worker")
        else:
            print(f"**Ready for an agent: {issue['id']}**")
    else:
        for part, who, fix in miss:
            print(f"missing {part} ({who}): {fix}")
        tail = "exempt: checkpoint" if verdict == "exempt" else (
            f"{verdict}, {len(miss)} missing" if miss else verdict)
        if owner_ready:
            tail += " (the owner added agent-ready after review: dispatch it; the claim removes both labels)"
        print(f"engine-ready-check: {issue['id']} {tail}")
    return 1 if miss and not owner_ready else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
