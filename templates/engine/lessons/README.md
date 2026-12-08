# Lessons

One file per lesson, named `<yyyy-mm-dd>-<kind-slug>.md`, so developers on different features never conflict. Every builder and verifier reads every file here before starting. Written by the coordinator from repeat review findings (`skills/findings-log`) and merged into main by a normal PR.

```
---
kind: <kind-slug>
red: false          # true from the third repeat: always a blocker
seen: [<ticket ids>]
---
<One rule, in the imperative, a builder can check before review.>
Evidence that meets it: <a test name, a probe and its result, or a screenshot>.
```
