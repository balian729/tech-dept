"""Git-derived signals: file exposure (hot vs frozen code) and blame-based line age."""

from __future__ import annotations

import subprocess
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from .config import HOT_FILE_WINDOW_DAYS


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def is_git_repo(repo: Path) -> bool:
    try:
        _git(repo, "rev-parse", "--is-inside-work-tree")
        return True
    except (RuntimeError, FileNotFoundError):
        return False


@lru_cache(maxsize=4096)
def _file_stats(repo_str: str, rel_path: str) -> tuple[int, int]:
    """(commit count, distinct authors) touching the file in the recent window."""
    repo = Path(repo_str)
    try:
        out = _git(
            repo, "log", f"--since={HOT_FILE_WINDOW_DAYS} days ago",
            "--format=%an", "--", rel_path,
        )
    except (RuntimeError, FileNotFoundError):
        return (0, 0)
    authors = [line.strip() for line in out.splitlines() if line.strip()]
    return (len(authors), len(set(authors)))


def exposure(repo: Path, rel_path: str) -> int:
    """1 = frozen legacy, 2 = occasionally touched, 3 = hot code (see SPECS §4)."""
    commits, authors = _file_stats(str(repo), rel_path)
    if commits >= 10 or authors >= 3:
        return 3
    if commits >= 2:
        return 2
    return 1


def line_age_days(repo: Path, rel_path: str, line: int) -> int | None:
    """Age of a specific line via git blame; None if unknown (untracked file etc.)."""
    try:
        out = _git(repo, "blame", "-L", f"{line},{line}", "--porcelain", "--", rel_path)
    except (RuntimeError, FileNotFoundError):
        return None
    for row in out.splitlines():
        if row.startswith("committer-time "):
            ts = int(row.split()[1])
            delta = datetime.now(timezone.utc) - datetime.fromtimestamp(ts, tz=timezone.utc)
            return delta.days
    return None
