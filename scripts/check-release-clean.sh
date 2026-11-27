#!/usr/bin/env bash
set -euo pipefail
bad=0
if find . -type f \( -name '*.pkl' -o -name '*.png' -o -name '*.pyc' -o -name '*.log' -o -name '*.pem' -o -name '*.key' -o -name '*.sqlite' -o -name '*.db' \) | grep -Ev '^\./(\.git|dist|build)/|/__pycache__/' | grep -q .; then
  echo "release contains forbidden binary/local artifacts" >&2
  find . -type f \( -name '*.pkl' -o -name '*.png' -o -name '*.pyc' -o -name '*.log' -o -name '*.pem' -o -name '*.key' -o -name '*.sqlite' -o -name '*.db' \) | grep -Ev '^\./(\.git|dist|build)/|/__pycache__/' >&2
  bad=1
fi
python3 - <<'PY' || bad=1
from pathlib import Path
import re, sys

pat = re.compile(
    r'(/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+|/srv/[A-Za-z0-9._-]+'
    r'|PRIVATE KEY|BEGIN OPENSSH|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]+'
    r'|substack\.sid=)',
    re.I,
)
skip_dirs = {'.git', 'dist', 'build', '__pycache__', '.venv'}
skip_files = {'scripts/check-release-clean.sh'}
hits = []
for path in Path('.').rglob('*'):
    if not path.is_file():
        continue
    rel = path.as_posix().lstrip('./')
    if rel in skip_files or any(part in skip_dirs for part in path.parts):
        continue
    try:
        text = path.read_text(errors='ignore')
    except Exception:
        continue
    for i, line in enumerate(text.splitlines(), 1):
        if pat.search(line):
            hits.append(f"{rel}:{i}:{line[:180]}")
if hits:
    print('possible sensitive string or local path found:', file=sys.stderr)
    print('\n'.join(hits), file=sys.stderr)
    sys.exit(1)
PY
exit "$bad"
