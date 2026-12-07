---
name: mission-delivery
description: Deliver repository changes with minimal diffs, root-cause fixes, focused tests, security review, and evidence-based completion reports.
---

# Mission delivery

1. Map the repository and inspect the relevant implementation before editing.
2. Reuse existing modules and dependencies; avoid duplicate architecture.
3. Preserve user changes and check Git status before work.
4. Make a small, reviewable change with tests for the acceptance criteria.
5. Run targeted tests first, then relevant regression tests.
6. Review the diff for secrets, unsafe inputs, permissions, and accidental changes.
7. Report exact files, commands, test outcomes, limitations, and any unverified behavior.
