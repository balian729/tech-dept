#!/usr/bin/env bash
# Verify a fix branch before opening a PR (SPECS §2 step 4).
# Usage: verify_fix.sh [repo_dir]
# Env: BASE_BRANCH (default main), BUILD_CMD, TEST_CMD, MAX_DIFF_LINES (default 300)
set -euo pipefail

REPO="${1:-.}"
BASE="${BASE_BRANCH:-main}"
MAX_DIFF="${MAX_DIFF_LINES:-300}"
cd "$REPO"

echo "== verify: diff size guardrail (<= $MAX_DIFF lines) =="
CHANGED_LINES=$(git diff --numstat "$BASE"...HEAD | awk '{add+=$1; del+=$2} END {print add+del+0}')
echo "changed lines vs $BASE: $CHANGED_LINES"
if [ "$CHANGED_LINES" -gt "$MAX_DIFF" ]; then
  echo "FAIL: diff exceeds guardrail, split the fix into smaller PRs" >&2
  exit 2
fi

if [ -n "${BUILD_CMD:-}" ]; then
  echo "== verify: build ($BUILD_CMD) =="
  bash -c "$BUILD_CMD"
fi

if [ -n "${TEST_CMD:-}" ]; then
  echo "== verify: tests ($TEST_CMD) =="
  bash -c "$TEST_CMD"
fi

echo "== verify: targeted re-scan of changed files (semgrep) =="
CHANGED_FILES=$(git diff --name-only "$BASE"...HEAD -- '*.py' '*.js' '*.ts' '*.java' '*.go' '*.rb' || true)
if [ -n "$CHANGED_FILES" ] && command -v semgrep >/dev/null 2>&1; then
  # shellcheck disable=SC2086
  semgrep scan --error --quiet --config auto $CHANGED_FILES
else
  echo "skip: no changed code files or semgrep not installed"
fi

echo "== verify: OK =="
