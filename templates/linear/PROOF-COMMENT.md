# Proof comment

Posted on the Linear issue by the builder when the PR opens (`skills/builder-ticket` step 5). A person taking over reads this instead of the thread. Every line links to evidence.

```markdown
**Ready for review: <issue id>** · PR <link> · head `<short sha>` · CI <link> · rounds <n>

| # | Acceptance criterion | Test | Live drive | Result |
|---|---|---|---|---|
| 1 | <criterion, shortened> | `<test name>` | <verify block step or screenshot link> | pass |

Prototype vs actual: <link to the issue section, UI issues only; "n/a" otherwise>

**Decisions I made** (engineering; reverse any in review)
- <Q<n>: the choice and why, or "none">

**Waiting on the PO** (built on an assumption; nothing waits)
- <Q<n> needs-po | needs-po-critical: the assumption, or "none">

**Not done / follow-ups**
- <anything out of scope that came up, with its issue link, or "none">

Merged: <added by the coordinator after the merge (Gate 5), by editing this comment or, where it cannot, as a reply to it: merged sha, CI run link, eval result or "n/a because ...">
```

A builder that stops before a PR posts no proof comment. A spec mismatch goes to the coordinator and the planner, who fixes the ticket text before the ready check runs again; a review loop that stops with a red open is labelled `needs-dev` (`skills/review-loop-runner` step 5).
