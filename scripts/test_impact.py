#!/usr/bin/env python3
"""Print changed paths and conservative test-file candidates; does not run tests."""
import subprocess
import sys
r=subprocess.run(['git','diff','--name-only','HEAD'],text=True,capture_output=True)
if r.returncode: print(r.stderr.strip() or 'Not a Git repository'); sys.exit(r.returncode)
files=[x for x in r.stdout.splitlines() if x]
if not files: print('No tracked changes relative to HEAD.'); raise SystemExit(0)
print('CHANGED PATHS')
for f in files: print(f'- {f}')
print('\nTEST CANDIDATES (heuristic; verify project conventions)')
for f in files:
 if '/test' in f.lower() or f.lower().startswith('test') or f.endswith(('.spec.ts','.test.ts','.spec.tsx','.test.tsx','.spec.js','.test.js')): print(f'- {f}')
 else:
  stem=f.rsplit('.',1)[0]
  for suffix in ('.test.ts','.spec.ts','.test.tsx','.spec.tsx','.test.js','.spec.js','_test.py'):
   print(f'- {stem}{suffix} (candidate)')
