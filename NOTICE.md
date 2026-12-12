# Notices

## pstack

The engine borrows ideas from pstack, and some short rules are adapted from it with their wording changed:

- The set and the names of the principles in `PRINCIPLES.md`.
- The router: a short core per thread, with leaves loaded when a trigger fires (`ROUTER.md`).
- Delta review rounds: the full review runs once, and later rounds check only the change and its callers (`skills/pr-review-gate` step 5 and section 1a).
- "What the diff breaks": block only on a failure that can be shown, and leave problems that were already there out of the ticket (`gates/QUALITY-GATES.md` Gate 3).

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
