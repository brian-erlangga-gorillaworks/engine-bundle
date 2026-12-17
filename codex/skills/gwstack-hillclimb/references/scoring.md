# Collect and compare

Choose one source. Resolve paths from this skill's real directory after following any junction. Keep reports in a private scratch folder outside the product. The comparator only reads local JSON. It never runs an evaluator, calls models or promotes a baseline.

## GWStack pipeline

Use a trusted evaluator from a bundle with `--trial` support. Copy the approved pipeline config to an isolated experiment directory, preserving its original cases and the resolved baseline path. Check that any declared baseline exists. Use a new experiment with no baseline field only when no approved baseline exists. Use opaque IDs. Add a `group` and `split` to each known answer and a top-level policy. Keep smoke coverage separate. Freeze this file before the first run.

```yaml
repeat: 3
hillclimb:
  objective: quality
  min_gain: 0.02
  max_seconds: 30
cases:
  - input: files/a.txt
    group: layout-a
    split: dev
    expect: {total_hours: 8}
  - input: files/b.txt
    group: layout-b
    split: validation
    expect: {total_hours: 6}
```

From the engine root, substitute an actual revision or patch digest and a new filename each time. Keep the product's score contract unchanged. The revision label is caller supplied. Verify it independently.

```powershell
python -B scripts/gwstack_pipeline_eval.py run --repo $repo --config $frozen --revision $sha --trial $report
```

Exit 1 records a failed acceptance gate that can still serve as a baseline for improvement. Exit 2 means stop. Trials omit normal named artifacts. Run development-only diagnostics separately to inspect specific misses. Never inspect individual validation results, including hashed ones. The split is procedural, not a security boundary. Use a separate trusted grader for blind final acceptance. Pipeline timings cover known-answer commands per repeat, excluding smoke. Token counts are unavailable through this adapter.

## GWStack skill evaluations

Use already measured `gwstack_evals.py` reports with identical task fingerprints, pinned settings, distinct committed versions and complete usage. Skip dry runs. Do not launch the legacy spell runner to manufacture data. Keep one external split file fixed across all revisions. Use the actual task IDs.

```json
{"repeat":3,"policy":{"objective":"tokens","min_gain":0.1},"tasks":{"task-a":{"split":"dev","group":"source-a"},"task-b":{"split":"validation","group":"source-b"}}}
```

Pass `--tasks split.json` before the reports. Total tokens are input plus output. Never add cached tokens twice or equate token counts with spend. Use a separate dataset if all tasks share the same source family.

## Other local workflows

Produce the same per-version format from a trusted test harness. Pin a content digest of the dataset, rubric, environment and scorer in `contract`. One boolean per independent repeat per check. Missing runs must hold. Guards are mandatory pass/fail controls such as no duplicate saves or no wrong-person assignments. A false guard rejects a candidate. Never include names, prompts, raw outputs or answer values.

```json
{
  "revision":"change-a", "contract":"frozen-digest", "repeat":1,
  "policy":{"deterministic":true,"objective":"quality"},
  "guards":{"no_wrong_save":true},
  "cases":{
    "a":{"group":"A","split":"dev","checks":{"exact":[false]}},
    "b":{"group":"B","split":"validation","checks":{"exact":[false]}}
  }
}
```

## Before comparison

Use `--baseline BASE.json` with one report. Exit 1 asks for investigation, exit 2 means invalid input. The observed spread and available headroom use fractions for quality and native units for cost or time. Individual flips are counted without printing case IDs. A flat mean can conceal swaps. For small samples report uncertainty explicitly. An empirical range cannot establish statistical significance.

The procedure adapts [Anthropic's hill-climb guide](https://github.com/anthropics/skills/blob/main/skills/claude-api/shared/evals/eval-hillclimb.md) for measurement feasibility, [Anthropic's agent evaluation guidance](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) for end-state grading, [OpenAI's evaluation practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices) for continuous evaluation, and [Hamel Husain and Shreya Shankar](https://hamel.dev/blog/posts/evals-faq/what-should-i-do-when-my-gold-eval-dataset-becomes-stale.html) for refreshing examples from observed errors. The local comparator and stopping limits are GWStack choices.

## Compare

```powershell
python -B "$skill/scripts/hillclimb.py" trial-0.json trial-1.json trial-2.json
```

Use only the files collected so far, up to three candidates. Index 0 is the original. Exit 0 keeps the latest candidate, 1 rejects it, 2 holds on invalid evidence. A stop flag ends iteration. A check losing passes rejects the candidate even when total accuracy improves. Exact case success requires every check in that repeat. Quality gains must clear the previous validation range. For `seconds` or `tokens`, supply per-repeat arrays with at least three measurements and require a lower non-overlapping range with quality preserved. Optional `min_gain` means an absolute fraction for quality or relative reduction for performance. Optional `max_seconds` and `max_tokens` cap each repeat. These observed ranges are a conservative heuristic, not confidence intervals. Report a small sample as inconclusive for generalization even when a change is retained.
