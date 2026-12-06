# Token & Tool-Call Efficiency (Claude Free Plan)

- **Search once, read narrowly:** Use `smart-code-search` or `scripts/repo_map.py` first; read specific line slices instead of whole files.
- **Skip noise:** Never read `node_modules/`, `.git/`, `__pycache__/`, build outputs, or lockfiles unless explicitly debugging dependency resolution.
- **Batch & deduplicate:** Group independent read-only checks; never repeat identical searches or commands without file changes in between.
- **Compact outputs:** Prefer concise bullet points, minimal diffs, and brief completion reports over verbose walkthroughs unless detailed coaching is requested.
- **Hard boundary:** Never trade away security scans, input/auth checks, or regression tests to save tokens.
