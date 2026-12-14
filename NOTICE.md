# Notices

## pstack

The engine borrows ideas from pstack, and some short rules are adapted from it with their wording changed:

- One owner per unit of work from build to merge, and a verifier that never wrote the code (`skills/gwstack-build`, `skills/gwstack-qa`).
- Prove it works on the real artifact, with a project-local way to drive the app (`skills/verify-harness`).
- Delta review rounds: the full review runs once, and later rounds check only the change and its callers (`skills/gwstack-qa`).
- "What the diff breaks": block only on a failure that can be shown, and leave problems that were already there out of the ticket (`skills/gwstack-qa`).
- Attack the premise and fix root causes (`ENGINE.md` sections 4 and 6).

Sources, on GitHub: the `pstack` folder of `cursor/plugins` (Lauren Tan), and its Claude Code port `michael-denyer/pstack-claude` (Michael Denyer). pstack is under the MIT licence:

```
MIT License

Copyright (c) 2026 Lauren Tan
Copyright (c) 2026 Michael Denyer

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
