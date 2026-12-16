#!/usr/bin/env python3
"""gwstack pipeline eval: score an LLM, OCR or reader pipeline on fixed real inputs with known answers.

  gwstack_pipeline_eval.py run [--repo PATH] [--config FILE] [--update-baseline] [--json]

Reads .engine/evals/pipeline.yaml (templates/engine/evals/pipeline.yaml documents every key), runs the
pipeline command once per input (times `repeat`), compares the fields it prints with the known answers,
checks the smoke inputs ran with every required field, and compares the result with the baseline.
Prints file names, field names and pass/fail only, never values, so real data stays out of logs.

Exit 0 gate passed, 1 gate failed (threshold missed or a regression), 2 configuration error.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import hashlib
from pathlib import Path
import json
import os
import re
import subprocess
import sys
import time
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwstack  # noqa: E402  (the shared YAML loader)


class ConfigError(Exception):
    pass


# ---------------------------------------------------------------- comparing one field

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y")


def _date(value: Any) -> str | None:
    text = str(value).strip()
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError:
        return None


def field_matches(actual: Any, expected: Any, rule: dict | None) -> bool:
    rule = rule or {}
    kind = rule.get("type", "exact")
    tol = float(rule.get("tolerance", 0) or 0)
    if actual is None:
        return expected is None
    if kind == "text":
        norm = lambda v: re.sub(r"\s+", " ", str(v)).strip().casefold()  # noqa: E731
        return norm(actual) == norm(expected)
    if kind == "number":
        a, e = _number(actual), _number(expected)
        return a is not None and e is not None and abs(a - e) <= tol + 1e-9
    if kind == "date":
        a, e = _date(actual), _date(expected)
        return a is not None and a == e
    if kind == "numbers":
        if not isinstance(actual, list) or not isinstance(expected, list) or len(actual) != len(expected):
            return False
        return all(field_matches(a, e, {"type": "number", "tolerance": tol}) for a, e in zip(actual, expected))
    if kind == "exact":
        return actual == expected
    raise ConfigError(f"compare type {kind!r} is not one of exact, text, number, date, numbers")


# ---------------------------------------------------------------- running the pipeline

def parse_output(stdout: str) -> dict | None:
    """The last JSON object in stdout: the whole output, else the last line that parses."""
    text = stdout.strip()
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except ValueError:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                value = json.loads(line)
                if isinstance(value, dict):
                    return value
            except ValueError:
                continue
    return None


def run_one(cmd: str, path: str, cwd: str, timeout: int) -> tuple[dict | None, str]:
    """Run the pipeline on one input. Returns (output or None, a short reason with no values)."""
    full, env = gwstack.eval_command(cmd, input=path)
    try:
        proc = subprocess.run(full, shell=True, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, f"timed out after {timeout}s"
    if proc.returncode != 0:
        return None, f"exit {proc.returncode}"
    out = parse_output(proc.stdout)
    if out is None:
        return None, "no JSON object on stdout"
    return out, ""


# ---------------------------------------------------------------- the eval

def load(repo: str, config: str | None) -> tuple[dict, str]:
    path = config or os.path.join(repo, ".engine", "evals", "pipeline.yaml")
    if not os.path.exists(path):
        raise ConfigError(f"no pipeline eval at {path} (copy templates/engine/evals/pipeline.yaml)")
    cfg = gwstack.read_yaml(path)
    if not isinstance(cfg, dict) or not cfg.get("run"):
        raise ConfigError(f"{path}: 'run' (the command for one input) is required")
    if "{input}" not in str(cfg["run"]):
        raise ConfigError(f"{path}: 'run' must contain {{input}}")
    seen = set()
    for case in cfg.get("cases") or []:
        if (not isinstance(case, dict) or not isinstance(case.get("input"), str) or not case["input"].strip()
                or not isinstance(case.get("expect"), dict) or not case["expect"]):
            raise ConfigError(f"{path}: every case needs 'input' and an 'expect' mapping")
        key = os.path.normcase(os.path.normpath(case["input"]))
        if key in seen:
            raise ConfigError("duplicate evaluation input")
        seen.add(key)
    return cfg, path


def evaluate(repo: str, cfg: dict, runner=run_one) -> dict:
    golden = os.path.join(repo, ".engine", "golden")
    cmd, timeout = str(cfg["run"]), int(cfg.get("timeout_seconds", 180))
    repeat = max(1, int(cfg.get("repeat", 1)))
    rules = cfg.get("compare") or {}
    required = list(cfg.get("required_fields") or [])
    started = time.monotonic()

    cases: dict[str, dict] = {}
    fields_right = fields_total = 0
    times = [0.0] * repeat
    for case in cfg.get("cases") or []:
        name = case["input"].replace(os.sep, "/")
        path = os.path.join(golden, name)
        field_pass = {f: True for f in case["expect"]}
        reasons = []
        checks = {f: [] for f in field_pass}
        for i in range(repeat):
            start = time.monotonic()
            out, reason = runner(cmd, path, repo, timeout) if os.path.exists(path) else (None, "input file missing")
            times[i] += time.monotonic() - start
            if out is None:
                reasons.append(reason)
            for field, expected in case["expect"].items():
                ok = out is not None and field in out and field_matches(out[field], expected, rules.get(field))
                checks[field].append(ok)
                fields_total += 1
                fields_right += ok
                field_pass[field] = field_pass[field] and ok
        cases[name] = {"pass": all(field_pass.values()), "fields": field_pass, "checks": checks,
                       "reason": sorted(set(reasons))[0] if reasons else ""}

    smoke: dict[str, dict] = {}
    patterns = cfg.get("smoke_glob") or []
    patterns = [patterns] if isinstance(patterns, str) else patterns
    paths = sorted({p for pat in patterns for p in glob.glob(os.path.join(golden, pat))})
    for path in paths:
        name = os.path.relpath(path, golden).replace(os.sep, "/")
        out, reason = runner(cmd, path, repo, timeout)
        missing = [f for f in required if out is not None and out.get(f) in (None, "")]
        ok = out is not None and not missing
        smoke[name] = {"pass": ok, "ran": out is not None, "reason": reason or (f"missing {', '.join(missing)}" if missing else "")}

    return {
        "name": cfg.get("name", "pipeline"),
        "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seconds": round(time.monotonic() - started, 1),
        "repeat": repeat,
        "case_seconds": times,
        "cases": cases,
        "smoke": smoke,
        "metrics": {
            "case_pass": _share(sum(c["pass"] for c in cases.values()), len(cases)),
            "field_accuracy": _share(fields_right, fields_total),
            "smoke_pass": _share(sum(s["pass"] for s in smoke.values()), len(smoke)),
        },
        "counts": {"cases": len(cases), "smoke": len(smoke)},
    }


def _share(n: int, d: int) -> float:
    return round(n / d, 4) if d else None


def regressions(report: dict, baseline: dict | None) -> list[str]:
    if not baseline:
        return []
    out = []
    for name, base in (baseline.get("cases") or {}).items():
        now = report["cases"].get(name)
        if now is None:
            out.append(f"case {name}: missing baseline case")
            continue
        for field, ok in (base.get("fields") or {}).items():
            if field not in now["fields"]:
                out.append(f"case {name}: missing baseline field {field}")
            elif ok and not now["fields"][field]:
                out.append(f"case {name}: field {field} passed in the baseline and fails now")
    for name, ok in (baseline.get("smoke") or {}).items():
        now = report["smoke"].get(name)
        if now is None:
            out.append(f"smoke {name}: missing baseline input")
        elif ok and not now["pass"]:
            out.append(f"smoke {name}: passed in the baseline and fails now ({now['reason']})")
    return out


def gate(report: dict, cfg: dict, baseline: dict | None) -> list[str]:
    g = cfg.get("gate") or {}
    m = report["metrics"]
    out = []
    for key, metric in (("min_case_pass", "case_pass"), ("min_field_accuracy", "field_accuracy"), ("min_smoke_pass", "smoke_pass")):
        need = float(g.get(key, 1.0))
        if m[metric] is None:
            if metric == "case_pass" or (metric == "smoke_pass" and cfg.get("smoke_glob")):
                out.append(f"{metric} has no inputs")
            continue
        if m[metric] + 1e-9 < need:
            out.append(f"{metric} {m[metric]:.0%} is under {key} {need:.0%}")
    if g.get("no_regression", True):
        out += regressions(report, baseline)
    return out


def baseline_of(report: dict) -> dict:
    """Pass/fail only: safe to commit."""
    return {
        "name": report["name"],
        "at": report["at"],
        "cases": {n: {"pass": c["pass"], "fields": c["fields"]} for n, c in report["cases"].items()},
        "smoke": {n: s["pass"] for n, s in report["smoke"].items()},
        "metrics": report["metrics"],
    }


def summary(report: dict, problems: list[str]) -> str:
    m, c = report["metrics"], report["counts"]
    accuracy = "unscored" if m["field_accuracy"] is None else f'{m["field_accuracy"]:.0%}'
    lines = [f"pipeline eval {report['name']}: "
             f"{sum(x['pass'] for x in report['cases'].values())}/{c['cases']} known-answer files, "
             f"{sum(x['pass'] for x in report['smoke'].values())}/{c['smoke']} smoke, "
             f"field accuracy {accuracy}, {report['seconds']}s"]
    for name, case in report["cases"].items():
        if not case["pass"]:
            bad = [f for f, ok in case["fields"].items() if not ok]
            lines.append(f"  fail {name}: {', '.join(bad)}" + (f" ({case['reason']})" if case["reason"] else ""))
    for name, s in report["smoke"].items():
        if not s["pass"]:
            lines.append(f"  smoke fail {name}: {s['reason']}")
    lines += [f"  gate: {p}" for p in problems]
    lines.append("gate: passed" if not problems else f"gate: FAILED ({len(problems)})")
    return "\n".join(lines)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def trial_scope(repo, cfg, baseline):
    """Freeze labels, scoring, input bytes and groups before running a candidate."""
    root = Path(repo) / ".engine/golden"
    policy = cfg.get("hillclimb")
    if not isinstance(policy, dict):
        raise ConfigError("set the hillclimb policy before collecting trials")
    if policy.get("objective") == "tokens" or "max_tokens" in policy:
        raise ConfigError("this pipeline does not measure tokens")
    if policy.get("objective") == "seconds" and cfg.get("repeat", 1) == 1:
        raise ConfigError("time comparisons require repeated measurements")
    count = cfg.get("repeat", 1)
    if type(count) is not int or (count < 3 and not (count == 1 and policy.get("deterministic") is True)):
        raise ConfigError("use three or more repeats for noisy trials")
    cases, groups, files = {}, {}, {}
    for case in cfg.get("cases") or []:
        name = case["input"].replace(os.sep, "/")
        split, group = case.get("split"), case.get("group")
        if split not in ("dev", "validation") or not isinstance(group, str) or not group.strip():
            raise ConfigError("every known answer needs a split and a group")
        if groups.setdefault(group, split) != split:
            raise ConfigError("a case family crosses splits")
        path = root / name
        if not path.is_file():
            raise ConfigError("missing trial input")
        key = hashlib.sha256(path.read_bytes()).hexdigest()
        if key in files.values():
            raise ConfigError("duplicate trial input content")
        files[name] = key
        cases[name] = dict(group=fingerprint(group), split=split)
    if set(groups.values()) != {"dev", "validation"}:
        raise ConfigError("need both development and validation examples")
    patterns = cfg.get("smoke_glob") or []
    for pattern in ([patterns] if isinstance(patterns, str) else patterns):
        matches = glob.glob(os.path.join(root, pattern))
        if not matches:
            raise ConfigError("empty smoke selection")
        for path in matches:
            files[os.path.relpath(path, root).replace(os.sep, "/")] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return fingerprint([cfg, files, baseline, hashlib.sha256(Path(__file__).read_bytes()).hexdigest()]), cases


def trial_report(cfg, report, baseline, revision, scope):
    contract, cases = scope
    guards = {fingerprint(k): v["pass"] for k, v in report["smoke"].items()}
    guards["baseline"] = not regressions(report, baseline)
    guards["ran"] = all(not c["reason"] for c in report["cases"].values())
    return dict(revision=revision, contract=contract, repeat=report["repeat"], policy=cfg["hillclimb"],
                seconds=report["case_seconds"], guards=guards,
                cases={fingerprint(k): dict(**cases[k], checks={fingerprint(f): flags
                       for f, flags in c["checks"].items()}) for k, c in report["cases"].items()})


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gwstack_pipeline_eval.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--repo", default=".")
    r.add_argument("--config")
    r.add_argument("--update-baseline", action="store_true")
    r.add_argument("--json", action="store_true", help="print the full report as JSON")
    r.add_argument("--trial", type=Path, help="exclusive local experiment report, suppress normal run artifacts")
    r.add_argument("--revision", help="candidate SHA or unique change fingerprint")
    args = p.parse_args(argv)
    if (args.trial and (args.update_baseline or args.json or not (args.revision or "").strip()
                        or args.trial.exists())) or (args.revision and not args.trial):
        p.error("use --trial NEW_FILE with --revision ID alone")
    repo = os.path.abspath(args.repo)
    try:
        cfg, path = load(repo, args.config)
        base_path = os.path.join(os.path.dirname(path), str(cfg.get("baseline", "baseline.json")))
        baseline = json.loads(Path(base_path).read_text(encoding="utf-8")) if os.path.exists(base_path) else None
        if args.trial:
            if args.trial.resolve() == Path(base_path).resolve():
                raise ConfigError("trial output cannot be the approved baseline")
            if "baseline" in cfg and baseline is None:
                raise ConfigError("explicit baseline is missing from experiment config")
            scope = trial_scope(repo, cfg, baseline)
        report = evaluate(repo, cfg)
        if args.trial:
            current, _ = load(repo, args.config)
            latest = json.loads(Path(base_path).read_text(encoding="utf-8")) if os.path.exists(base_path) else None
            if trial_scope(repo, current, latest) != scope:
                raise ConfigError("evaluation inputs changed during the trial")
            if (any(c["reason"] for c in report["cases"].values())
                    or any(not s["ran"] for s in report["smoke"].values())):
                raise ConfigError("incomplete command results cannot establish a trial")
            result = trial_report(cfg, report, baseline, args.revision, scope)
            with args.trial.open("x", encoding="utf-8") as fh:
                json.dump(result, fh, indent=2)
            # Never reveal validation misses or answer data to the tuning context.
            failures = gate(report, cfg, baseline)
            print("Trial captured. Acceptance gate", "failed" if failures else "passed")
            return 1 if failures else 0
    except (OSError, ValueError) as exc:
        print(f"pipeline eval: invalid or inaccessible evaluation data ({type(exc).__name__})", file=sys.stderr)
        return 2
    except ConfigError as exc:
        print(f"pipeline eval: {exc}", file=sys.stderr)
        return 2
    problems = gate(report, cfg, baseline)

    runs = os.path.join(os.path.dirname(path), "runs")
    os.makedirs(runs, exist_ok=True)
    with open(os.path.join(runs, report["at"].replace(":", "") + ".json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    print(json.dumps(report, indent=2) if args.json else summary(report, problems))

    if args.update_baseline:
        if problems:
            print("baseline not updated: resolve the gate failures first", file=sys.stderr)
            return 1
        with open(base_path, "w", encoding="utf-8") as fh:
            json.dump(baseline_of(report), fh, indent=2)
            fh.write("\n")
        print(f"baseline updated: {base_path}")
        return 0
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
