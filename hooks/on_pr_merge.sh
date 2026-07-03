#!/usr/bin/env bash
# Git post-merge hook — feeds a merged PR (identified from the merge commit)
# into Codex Prime. Wire it up as .git/hooks/post-merge or run manually.
set -euo pipefail

REPO_SLUG="$(basename "$(git rev-parse --show-toplevel)")"
MERGE_SHA="$(git rev-parse HEAD)"
MERGE_MSG="$(git log -1 --pretty=%B)"
AUTHOR="$(git log -1 --pretty=%an)"
FILES="$(git diff --name-only HEAD~1 HEAD)"

PR_NUMBER="$(printf '%s' "$MERGE_MSG" | grep -oE '#[0-9]+' | head -1 | tr -d '#' || true)"
PR_TITLE="$(printf '%s' "$MERGE_MSG" | head -1)"

python -c "
import json, sys, urllib.request
files = '''$FILES'''.strip().split('\n') if '''$FILES'''.strip() else []
payload = {
    'pr': {
        'repo_slug': '''$REPO_SLUG''',
        'number': '''$PR_NUMBER''' or 'unknown',
        'title': '''$PR_TITLE''',
        'author': '''$AUTHOR''',
        'merge_sha': '''$MERGE_SHA''',
        'merged_at': '$(date -Iseconds)',
        'body': '''$MERGE_MSG''',
        'touched_files': files,
    }
}
# Direct HTTP call to Cognee — same shape as codex_ingest_pr but no MCP
# The dataset name follows codex_prime__<repo-slug>
import os
url = os.getenv('COGNEE_URL', 'http://localhost:8000') + '/api/v1/remember'
# ... use codex_prime API for consistency
sys.stderr.write('[codex-prime] on_pr_merge: not implemented as pure shell — call the MCP tool instead\n')
"
