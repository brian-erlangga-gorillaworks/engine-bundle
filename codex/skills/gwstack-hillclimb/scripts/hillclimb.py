"""Compare frozen trial reports locally. No execution of commands from a report."""
import argparse
import json
import math
from pathlib import Path
import statistics
import sys


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(items):
    result = {}
    for key, value in items:
        require(key not in result, "duplicate key")
        result[key] = value
    return result


def number(x):
    return type(x) in (int, float) and math.isfinite(x) and x >= 0


def validate(report):
    policy, cases = report["policy"], report["cases"]
    n = report["repeat"]
    require(all(isinstance(report[k], str) and report[k].strip() for k in ("revision", "contract")),
            "missing revision or evaluation identity")
    require(type(n) is int and (n >= 3 or (n == 1 and policy.get("deterministic") is True)),
            "repeat noisy trials at least three times")
    require(isinstance(policy, dict) and policy.keys() <= {"deterministic", "max_seconds", "max_tokens",
            "objective", "min_gain"} and policy.get("objective", "quality") in ("quality", "tokens", "seconds")
            and number(policy.get("min_gain", 0)) and policy.get("min_gain", 0) <= 1,
            "invalid evaluation policy")
    require(isinstance(cases, dict) and {c["split"] for c in cases.values()} == {"dev", "validation"},
            "need development and validation cases")
    groups = {}
    for case in cases.values():
        group = case["group"]
        require(isinstance(group, str) and group.strip() and
                groups.setdefault(group, case["split"]) == case["split"], "overlapping case families")
        checks = case["checks"]
        require(isinstance(checks, dict) and checks and all(isinstance(v, list) and len(v) == n
                and all(type(x) is bool for x in v) for v in checks.values()), "incomplete check evidence")
    require(isinstance(report["guards"], dict) and all(type(g) is bool for g in report["guards"].values()),
            "invalid guard evidence")
    require(report["guards"].get("ran", True), "incomplete run")
    for k in ("seconds", "tokens"):
        cap = policy.get("max_" + k)
        values = report.get(k)
        if "max_" + k in policy:
            require(number(cap), "invalid limit")
        if values is not None or cap is not None or policy.get("objective") == k:
            require(isinstance(values, list) and len(values) == n and all(number(v) for v in values),
                    "missing or invalid usage measurements")
        if policy.get("objective") == k:
            require(n >= 3, "repeat performance comparisons at least three times")


def scores(report, split):
    rows = [c["checks"] for c in report["cases"].values() if c["split"] == split]
    return [sum(all(v[i] for v in row.values()) for row in rows) / len(rows) for i in range(report["repeat"])]


def signal(report):
    """Conservative feasibility check, not a confidence interval or acceptance test."""
    validate(report)
    policy = report["policy"]
    metric = policy.get("objective", "quality")
    gain = policy.get("min_gain", 0)
    reasons = []
    quality = scores(report, "validation")
    rows = [row for row in report["cases"].values() if row["split"] == "validation"]
    unstable = sum(any(len(set(v)) > 1 for v in row["checks"].values()) for row in rows)
    if metric == "quality":
        data = quality
        room = 1 - max(data)
        required = gain
        if not room or room + 1e-12 < gain:
            reasons.append("even perfect quality cannot clear the baseline and required gain")
    else:
        data = report[metric]
        room = min(data)
        required = gain * room
        if not room:
            reasons.append("performance floor reached")
    span = max(data) - min(data)
    if span and (span >= room or (required and span >= required)):
        reasons.append("observed variation competes with headroom or the intended improvement")
    if unstable and not (max(quality) - min(quality)):
        reasons.append("stable average hides changing validation outcomes")
    return dict(objective=metric, repeats=len(data), observed_range=[min(data), max(data)],
                spread=span, headroom=room, required_gain=required, validation_cases=len(rows),
                unstable_validation_cases=unstable, action="review" if reasons else "measure", reasons=reasons)


def compare(base, candidate):
    for report in (base, candidate):
        validate(report)
    require(all(base[k] == candidate[k] for k in ("policy", "contract", "repeat"))
            and base["cases"].keys() == candidate["cases"].keys()
            and base["guards"].keys() == candidate["guards"].keys(), "evaluation changed")
    require(all(bool(base.get(k)) == bool(candidate.get(k)) for k in ("seconds", "tokens")),
            "measurements changed")
    reasons = []
    for key, a in base["cases"].items():
        b = candidate["cases"][key]
        require(a["split"] == b["split"] and a["group"] == b["group"]
                and a["checks"].keys() == b["checks"].keys(), "split or checks changed")
        if any(sum(b["checks"][f]) < sum(v) for f, v in a["checks"].items()):
            reasons.append(a["split"] + " check regressed")
    if not all(candidate["guards"].values()):
        reasons.append("mandatory guard failed")
    policy = base["policy"]
    objective = policy.get("objective", "quality")
    for metric in ("seconds", "tokens"):
        if "max_" + metric in policy and max(candidate[metric]) > policy["max_" + metric]:
            reasons.append(metric + " limit exceeded")
    summary = {}
    for split in ("validation", "dev"):
        a, b = scores(base, split), scores(candidate, split)
        summary[split] = dict(cases=sum(c["split"] == split for c in base["cases"].values()),
                              before=statistics.mean(a), after=statistics.mean(b),
                              before_range=[min(a), max(a)], after_range=[min(b), max(b)])
        if min(b) < min(a) or statistics.mean(b) < statistics.mean(a):
            reasons.append(split + " exact outcomes regressed")
        if split == "validation" and objective == "quality":
            if min(b) <= max(a) or min(b) - max(a) + 1e-12 < policy.get("min_gain", 0):
                reasons.append("no clear validation gain")
    if objective != "quality":
        before, after = min(base[objective]), max(candidate[objective])
        if after >= before or after > before * (1 - policy.get("min_gain", 0)):
            reasons.append("no clear " + objective + " reduction")
    usage = {k: [statistics.mean(base[k]), statistics.mean(candidate[k])]
             for k in ("seconds", "tokens") if base.get(k) and candidate.get(k)}
    return dict(decision="reject" if reasons else "keep", reasons=sorted(set(reasons)),
                scores=summary, usage=usage)


def trajectory(reports):
    require(2 <= len(reports) <= 4, "compare a baseline and one to three changes")
    best = stalled = 0
    history = []
    for i, report in enumerate(reports[1:], 1):
        require(stalled < 2, "stop after two consecutive rejected changes")
        require(all(report["revision"] != prev["revision"] for prev in reports[:i]), "duplicate revision")
        result = compare(reports[best], report)
        history.append(dict(trial=i, compared_with=best, **result))
        if result["decision"] == "keep":
            best, stalled = i, 0
        else:
            stalled += 1
    return dict(best_index=best, stop=stalled >= 2 or len(history) == 3, rounds=history)


def from_tasks(result, plan):
    """Adapt completed GWStack task runs. This never starts a spell."""
    require(result.get("dry_run") is False and result.get("contract"), "need measured, fingerprinted task runs")
    mapping, n = plan["tasks"], plan["repeat"]
    require(set(mapping) == set(result["tasks"]) == {r["id"] for r in result["runs"]},
            "missing or extra tasks")
    cases = {}
    rows = []
    for key, meta in mapping.items():
        series = [r for r in result["runs"] if r["id"] == key]
        require(len(series) == n and all(r["checks"] and r["usage_complete"] is True for r in series),
                "incomplete task runs or token counts")
        checks = {"outcome": [r["pass"] for r in series]}
        names = [c["name"] for c in series[0]["checks"]]
        require(len(set(names)) == len(names) and all([c["name"] for c in r["checks"]] == names for r in series),
                "inconsistent task checks")
        for i in range(len(names)):
            checks[str(i)] = [r["checks"][i]["ok"] is True and r["checks"][i]["bugs"] == 0 for r in series]
        cases[key] = dict(split=meta["split"], group=meta["group"], checks=checks)
        rows.append(series)
    require(all(number(r[k]) for r in result["runs"] for k in ("seconds", "tokens")), "missing measurements")
    usage = {k: [sum(r[k] for r in repeat) for repeat in zip(*rows)] for k in ("seconds", "tokens")}
    return dict(revision=result["engine"], contract=result["contract"], policy=plan["policy"],
                cases=cases, repeat=n, guards={}, **usage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", action="store_true", help="check feasibility before tuning")
    parser.add_argument("--tasks", type=Path, help="frozen task split for GWStack skill evaluations")
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        reports = [json.loads(p.read_text(encoding="utf-8-sig"), object_pairs_hook=unique) for p in args.reports]
        if args.tasks:
            plan = json.loads(args.tasks.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
            reports = [from_tasks(r, plan) for r in reports]
        if args.baseline:
            require(len(reports) == 1, "supply one baseline")
            out = signal(reports[0])
            print(json.dumps(out, indent=2))
            return int(out["action"] != "measure")
        out = trajectory(reports)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        reason = str(exc) if type(exc) is ValueError else "invalid or missing trial report"
        print("Hold: " + reason, file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2))
    return 0 if out["rounds"][-1]["decision"] == "keep" else 1


if __name__ == "__main__":
    sys.exit(main())
