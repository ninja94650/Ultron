#!/usr/bin/env python3
"""Print a bounded, dependency/build-output-free repository map."""
import argparse, os, subprocess
from pathlib import Path
SKIP={'.git','node_modules','.next','.nuxt','.turbo','dist','build','coverage','.venv','venv','__pycache__','.pytest_cache','.mypy_cache','target','vendor'}
MANIFESTS={'package.json','pnpm-workspace.yaml','pnpm-lock.yaml','yarn.lock','package-lock.json','pyproject.toml','requirements.txt','Cargo.toml','go.mod','pom.xml','build.gradle','Gemfile','composer.json','Dockerfile','Makefile','AGENTS.md','CLAUDE.md','README.md'}
def main():
 p=argparse.ArgumentParser(); p.add_argument('root',nargs='?',default='.'); p.add_argument('--max-files',type=int,default=80); a=p.parse_args()
 root=Path(a.root).resolve(); count=0
 if not root.is_dir(): raise SystemExit(f'Not a directory: {root}')
 print(f'ROOT {root}')
 for cur,dirs,files in os.walk(root):
  dirs[:]=sorted(d for d in dirs if d not in SKIP and not d.startswith('.cache'))
  rel=Path(cur).relative_to(root)
  for name in sorted(files):
   f=Path(cur)/name
   if name in MANIFESTS or (f.suffix in {'.ts','.tsx','.js','.jsx','.py','.rs','.go','.java','.cs','.cpp','.h','.sql','.md','.yml','.yaml'} and count<a.max_files):
    print((str(rel/'')+name).replace('\\','/')); count+=1
    if count>=a.max_files and name not in MANIFESTS: return
if __name__=='__main__': main()
