#!/usr/bin/env python3
"""Small local context report: tracked file count, top-level entries and diff summary."""
import subprocess
import sys
root=sys.argv[1] if len(sys.argv)>1 else '.'
def run(args): return subprocess.run(args,cwd=root,text=True,capture_output=True)
r=run(['git','ls-files'])
if r.returncode: print('Git metadata unavailable; run from a Git repository.'); raise SystemExit(0)
files=[x for x in r.stdout.splitlines() if x]
print(f'Tracked files: {len(files)}')
print('Top-level tracked paths:')
for x in sorted({f.split('/')[0] for f in files})[:30]: print(' - '+x)
r=run(['git','diff','--stat'])
print('Working diff:')
print(r.stdout.strip() or ' clean (unstaged)')
