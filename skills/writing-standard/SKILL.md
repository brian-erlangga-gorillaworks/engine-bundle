---
name: "writing-standard"
description: "The engine's writing standard for anything a person reads: PR bodies, commit messages, Linear tickets and updates, owner messages, docs. Pick the document's mode, write one instruction per sentence and one name per thing, and strip the tells of machine-written text."
---

# Writing standard

People read the engine's output between other work, and some read it in a second language. Clear text saves them minutes every time. Every PR body, Linear update and owner message passes this before it is sent.

## 1. Pick the mode first
| Mode | For | Shape |
|---|---|---|
| Tutorial | someone learning by doing | steps that always work, in order, with the result of each |
| How-to | someone with a task | the goal, then numbered steps, no theory |
| Reference | someone looking a fact up | tables and lists, complete, no story |
| Explanation | someone asking why | prose, the reasoning, the trade-offs |
| Update | someone catching up (PR body, status) | outcome first, then what they need to do, then detail |

One document, one mode. A README links to the others rather than mixing them.

## 2. Sentences
- One instruction per sentence. One idea per paragraph.
- One name per thing. Pick "verifier" and never also say "checker" or "reviewer agent" for it.
- Active voice, present tense, the actor named: "The coordinator merges", not "PRs are merged".
- Plain, common words. Define a term the first time, or do not use it.
- Numbers, names and commands exact; units always.
- Lead with the outcome or the ask.

## 3. Remove machine tells
Cut on sight:
1. Openers and closers that say nothing ("Great question", "I hope this helps", "Let me know if").
2. Hedges stacked on facts ("it seems that it might potentially").
3. Inflated words: "robust", "seamless", "leverage", "delve", "crucial", "comprehensive", "cutting-edge".
4. Triplets used for rhythm rather than content.
5. Bold sprinkled for emphasis; headings on a five-line message.
6. Em-dash chains and arrow chains in prose. Use full sentences.
7. Restating the question before answering it.
8. Summaries of what was just said.
9. Claims of thoroughness ("I carefully reviewed") instead of the evidence.
10. Apologies and enthusiasm.

## 4. PR bodies
Under 40 lines above the review summary, in this order: **Why** (the user problem), **What changed** (plain words), **Scope** (what is and is not touched), **Trade-offs** (what was chosen against what), **Blast radius** (`skills/blast-radius`, or "none: no shared contract"), **Verification** (the verify block summary and links). Then the review summary.

## 5. Commit messages
Subject under 72 characters, imperative, says what changes for a user or a caller. Body: why, and anything a later reader of `git log` would need. Each claim exactly as the code does it (Gate 2).
