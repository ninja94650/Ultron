#!/usr/bin/env python3
"""Summarize the current Git diff without printing file contents."""
import subprocess
import sys
cmd=['git','diff','--stat']
r=subprocess.run(cmd,text=True,capture_output=True)
if r.returncode: print(r.stderr.strip() or 'Not a Git repository'); sys.exit(r.returncode)
print(r.stdout.strip() or 'No unstaged diff.')
r=subprocess.run(['git','status','--short'],text=True,capture_output=True)
if r.returncode==0:
 print('\nSTATUS'); print(r.stdout.strip() or 'Clean working tree')
