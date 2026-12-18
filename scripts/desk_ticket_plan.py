"""Render an engine proposal in North Star at /#ticket-plan. No service restart.

Run python -B scripts/desk_ticket_plan.py <proposal.json> and reload that URL.
Use --clear to remove the local snapshot. The static page is readable by any
local visitor to this dashboard. Supply shareable review text only.
"""
import argparse
from html import escape
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID


INDEX = Path(__file__).resolve().parents[1] / "board/runners/index.html"
START = b"<!-- ticket-plan:start -->"
END = b"<!-- ticket-plan:end -->"


def text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected non-empty text")
    return escape(value)


def rows(record, key):
    if not isinstance(record[key], list):
        raise ValueError(f"Expected a list for {key}")
    return record[key]


def items(values):
    return "".join(f"<li>{text(value)}</li>" for value in values)


def ticket_card(ticket, changes, names, join):
    needs = ", ".join(text(names.get(key, key)) for key in rows(ticket, "needs"))
    dependency = f'<p class="proposalNeeds">Requires {needs}</p>' if needs and not join else ""
    files = "".join(f"<code>{text(file)}</code>" for file in rows(ticket, "files"))
    issues = ""
    if "issues" in ticket:
        links = "".join(
            f'<div><strong>{text(issue)}</strong><span>{changes.get(issue, "")}</span></div>'
            for issue in rows(ticket, "issues"))
        if links:
            issues = f'<div class="proposalIssues" aria-label="Linear issues">{links}</div>'
    criteria = items(rows(ticket, "criteria"))
    if not criteria:
        raise ValueError("Each ticket needs acceptance criteria")
    return f"""<article class="proposalCard">
<h3>{text(ticket['title'])}</h3>
{dependency}
{issues}
<details><summary>How to verify this work</summary>
<div class="loopGuide" aria-label="Planned review steps">
<strong>Planned review loop</strong>
<ol>
<li><b>Build and test</b><p>{text(ticket['proof'])}</p></li>
<li><b>Run the assigned checks</b><p>Check this revision in isolation. A failing check goes back to its builder.</p></li>
<li><b>Independent review</b><p>Compare the change and its tests with the criteria below. Look for an example that breaks each expected result.</p></li>
<li><b>Repair and recheck</b><p>Resolve red blockers and yellow required fixes. Blue suggestions can wait. Review the changed revision again.</p></li>
<li><b>Integrate</b><p>Recheck dependencies and conflicts. The combined feature still needs its full checks, sweep and final review.</p></li>
</ol></div>
<b>Acceptance criteria</b><ul>{criteria}</ul><div class="proposalFiles">{files or "No files specified"}</div>
</details></article>"""


def metrics(plan):
    values = []
    for key, label in (("existingCount", "Existing child issues"), ("newCount", "New Linear issues"),
                       ("peak", "Max. builders at once")):
        if key not in plan:
            continue
        count = plan[key]
        if type(count) is not int or count < 0:
            raise ValueError(f"Expected a non-negative count for {key}")
        values.append(f"<div><strong>{count}</strong>{label}</div>")
    return '<div class="proposalCounts">' + "".join(values) + "</div>" if values else ""


def workflow(tickets, peak, changes, names):
    """Group by dependency depth. Do not infer worker capacity or invent barriers."""
    pending = {t["id"]: t for t in tickets}
    levels = []
    while pending:
        ready = [t for t in pending.values() if not any(key in pending for key in rows(t, "needs"))]
        if not ready:
            raise ValueError("Circular assignment dependencies")
        for ticket in ready:
            del pending[ticket["id"]]
        levels.append(ready)
    together = 1 < len(levels[0]) <= peak and not any(t["needs"] for t in levels[0])
    pair = (together and len(levels) == 2 and len(levels[0]) == 2 and len(levels[1]) == 1
            and set(levels[1][0]["needs"]) == {t["id"] for t in levels[0]})
    columns = []
    for index, group in enumerate(levels):
        caption = ""
        if index == 0:
            heading = "Start together" if together else "First assignments"
            if together:
                caption = "One builder per assignment"
        elif pair:
            heading = "After both pass review"
            caption = "One available builder takes over. No extra machine is needed."
        else:
            heading = "Then" if len(levels) == 2 else f"Step {index + 1}"
        cards = "\n".join(ticket_card(t, changes, names, pair) for t in group)
        subtitle = f'<p class="proposalCaption">{caption}</p>' if caption else ""
        columns.append(f'<section class="proposalStage"><h2>{heading}</h2>{subtitle}{cards}</section>')
    arrow = '<span class="proposalArrow" aria-hidden="true">→</span>'
    layout = " proposalPair" if len(columns) == 2 else ""
    return f'<div class="proposalFlow{layout}">{arrow.join(columns)}</div>'


def render(plan):
    tickets = rows(plan, "tickets")
    if not tickets or len({text(t["id"]) for t in tickets}) != len(tickets):
        raise ValueError("Supply at least one ticket and unique IDs")
    project = f' data-project="{UUID(text(plan["projectId"]))}"' if "projectId" in plan else ""
    counts = metrics(plan)
    names = {t["id"]: t["title"] for t in tickets}
    ids = {item for ticket in tickets for item in ticket.get("issues", [])}
    changes = {}
    parent_note = ""
    for change in rows(plan, "changes"):
        key, action = change["id"], change["action"]
        text(key)
        text(action)
        prefix, sep, rest = action.partition(" · ")
        if sep and prefix in names:
            action = rest
        if key.lower() == "parent issues":
            parent_note = f'<p>{text(action)}</p>'
        else:
            changes[key] = text(action)
    chart = workflow(tickets, plan.get("peak", 0), changes, names)
    other = "".join(f"<div><dt>{text(key)}</dt><dd>{item}</dd></div>"
                    for key, item in changes.items() if key not in ids)
    if other:
        other = f'<details><summary>Other issue details</summary><dl>{other}</dl></details>'
    parents = parent_note
    if "parentCount" in plan:
        if type(plan["parentCount"]) is not int or plan["parentCount"] < 0:
            raise ValueError("Invalid parent count")
        if plan["parentCount"]:
            message = ("The parent issue groups the work. It does not need a builder." if plan["parentCount"] == 1
                       else f'The {plan["parentCount"]} parent issues group the work. They do not need builders.')
            parents = f'<p class="proposalParents">{message}</p>'
            if parent_note:
                other += f'<details><summary>How parent issues are tracked</summary>{parent_note}</details>'
    gates = items(rows(plan, "gates"))
    alternatives = items(rows(plan, "alternatives"))
    return f"""<p class="eyebrow">Proposed work plan · {text(plan['status'])}</p>
<h1 class="proposalTitle"{project}>{text(plan['title'])}</h1>
<p class="proposalIntro">{text(plan['summary'])}</p>
{counts}
<p class="proposalTiming">Each assignment can enter independent review as soon as its checks pass. Reviews can overlap with other builds or reviews when capacity allows.</p>
{chart}
{parents}
<details class="reviewLayers"><summary>What does verification cover?</summary>
<p>This is the review guide. Only recorded results on the Verification page show what ran.</p>
<ul>
<li><b>Code structure</b> · Check ownership, boundaries and unexpected changes.</li>
<li><b>Static analysis</b> · Inspect configured type, lint and build results.</li>
<li><b>Behavior</b> · Test each expected result and a case that should fail.</li>
<li><b>Formal methods</b> · Where configured, check invariants such as a retry never creating a second record.</li>
<li><b>Runtime</b> · Exercise real journeys on the integrated revision.</li>
<li><b>Feedback</b> · Turn repeat defects into regression checks and run them after repairs.</li>
<li><b>Independent judgment</b> · Compare the diff and tests with the approved intent. Escalate unresolved risk.</li>
</ul></details>
<div class="proposalGrid">
<section class="proposalGates"><h2>Before proceeding</h2>
<ol>{gates or "<li>No conditions listed</li>"}</ol></section>
<div class="proposalFolds"><details><summary>Why this grouping?</summary><ul>{alternatives or "<li>None listed</li>"}</ul></details>
{other}</div>
</div>
<p class="proposalRev">Local snapshot · Revision <code>{text(plan['revision'])}</code></p>"""


def install(source, index=INDEX):
    page = index.read_bytes()
    if page.count(START) != 1 or page.count(END) != 1 or page.index(START) >= page.index(END):
        raise ValueError("Missing or ambiguous proposal slot")
    markup = "<h1>No proposal loaded</h1>" if source is None else render(
        json.loads(source.read_text(encoding="utf-8-sig")))
    updated = (page[:page.index(START) + len(START)] + b"\n" +
               markup.encode("utf-8") + b"\n" + page[page.index(END):])
    if updated == page:
        return
    # Readers always see one complete snapshot. Never overwrite unrelated edits.
    with NamedTemporaryFile(dir=index.parent, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(updated)
    try:
        if index.read_bytes() != page:
            raise ValueError("Dashboard changed during rendering. Retry with the latest page.")
        tmp.replace(index)
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("source", type=Path, nargs="?")
    action.add_argument("--clear", action="store_true")
    args = parser.parse_args()
    try:
        install(args.source)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.error(f"Proposal unchanged. {exc}")
    print("Proposal cleared." if args.clear else "Proposal rendered. Reload /#ticket-plan.")
