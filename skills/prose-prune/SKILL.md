---
name: "prose-prune"
description: "Cut agent-facing text that does not change behaviour: for each paragraph of a skill or role page, test whether removing it changes what agents do (with skills/skill-evals), and remove what does not. Run on the engine at each release and on a team's .engine/ text at checkpoints."
---

# Prune the prose

Every line in a skill costs every thread that reads it, forever. Lines that do not change behaviour are pure cost, and they dilute the lines that do. This skill keeps only the text that earns its place.

## Run it
1. **Pick the text:** a skill, role page, brief or the team's `.engine/RULES.md`. One file per pass.
2. **Mark candidates:** paragraphs that restate another file, explain why at length, give examples the agent does not need, or soften a rule ("try to", "where possible"). Rules, gate references, commands, formats and anything a check reads are never candidates.
3. **Test each candidate** with `skills/skill-evals`: the file with and without it, on that skill's cases. A candidate whose removal changes no score is cut. One whose removal lowers a score stays, and is a sign the case set should name what it protects.
4. **Replace before you cut** where a paragraph holds a rule a check could enforce: move it to a check (`skills/correct`) and keep one line pointing to it.
5. **Report:** lines before and after, what was cut, the eval table. One PR per file.

## Rules
- Never prune the safety floor (`ENGINE.md` section 3) or the gates' red kinds, whatever the evals say.
- Shorter is not the goal; same behaviour with less reading is.
