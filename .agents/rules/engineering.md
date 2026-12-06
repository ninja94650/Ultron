# Engineering Standards (v2.1.0)

Follow root `CLAUDE.md` (mirrored in `AGENTS.md`) and load skills from `shared/skills/` / `.claude/skills/` only when relevant to the active task.
- **Isolation:** Operate strictly within the current repository root; never carry over code assumptions or state from other projects.
- **Safety & Quality:** Inspect `git status`, reuse existing patterns, scope diffs tightly, validate untrusted input, enforce server-side authorization, preserve uncommitted work, and verify changes with real test execution.
- **No shortcuts:** Token efficiency must never bypass security review, migration checks, or `release-readiness-gate` evidence.
