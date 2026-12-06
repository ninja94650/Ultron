#!/usr/bin/env python3
"""Generate a concise session handoff template."""
import argparse
from pathlib import Path
p=argparse.ArgumentParser(); p.add_argument('--output',default='SESSION_HANDOFF.md'); p.add_argument('--goal',default=''); a=p.parse_args()
content=("# Session Handoff\n\n## Goal\n" + (a.goal or '[One-sentence objective]') + "\n\n## Acceptance criteria\n- [ ] [Observable requirement]\n\n## Repository state\n- Branch / commit: [fill in]\n- Working tree: [clean/dirty]\n\n## Decisions and constraints\n- [Confirmed decision]\n\n## Files changed\n- [path] — [reason]\n\n## Verification\n- Command: `[command]` — [actual result]\n\n## Remaining work / blockers\n1. [Next smallest safe step]\n\n## Notes\n- Distinguish confirmed facts from assumptions. Do not add secrets or full logs.\n")
out=Path(a.output); out.write_text(content,encoding='utf-8'); print(out.resolve())
