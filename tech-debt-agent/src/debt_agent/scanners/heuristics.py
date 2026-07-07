"""Own heuristics on top of external scanners:

- stale TODO/FIXME/HACK/XXX markers (age via git blame, see SPECS §1)
- god-file candidates (files above the line threshold)
"""

from __future__ import annotations

import re
from pathlib import Path

from ..config import CODE_EXTENSIONS, GOD_FILE_LINES, SKIP_DIRS, STALE_TODO_DAYS
from ..gitinfo import is_git_repo, line_age_days
from ..models import Issue, IssueType, Severity, Source

MARKER_RE = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b[:\s]?(.*)", re.IGNORECASE)
MAX_MARKERS = 500


def _code_files(repo: Path):
    for path in repo.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in CODE_EXTENSIONS:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        yield path


def scan(repo: Path) -> list[Issue]:
    issues: list[Issue] = []
    has_git = is_git_repo(repo)
    markers_found = 0

    for path in _code_files(repo):
        rel = path.relative_to(repo).as_posix()
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue

        if len(lines) > GOD_FILE_LINES:
            issues.append(
                Issue(
                    id=f"heur-god-file-{rel}",
                    source=Source.heuristic,
                    type=IssueType.code_smell,
                    severity=Severity.major,
                    file=rel,
                    line=1,
                    message=f"God-file candidate: {len(lines)} lines (threshold {GOD_FILE_LINES})",
                    rule="heur:god-file",
                    effort_minutes=120,
                    tags=["god-object"],
                )
            )

        if markers_found >= MAX_MARKERS:
            continue
        for lineno, text in enumerate(lines, start=1):
            match = MARKER_RE.search(text)
            if not match:
                continue
            markers_found += 1
            age = line_age_days(repo, rel, lineno) if has_git else None
            stale = age is not None and age > STALE_TODO_DAYS
            age_note = f", age {age}d" if age is not None else ""
            issues.append(
                Issue(
                    id=f"heur-todo-{rel}-{lineno}",
                    source=Source.heuristic,
                    type=IssueType.code_smell,
                    severity=Severity.major if stale else Severity.minor,
                    file=rel,
                    line=lineno,
                    message=(
                        f"{match.group(1).upper()} marker{age_note}: "
                        f"{match.group(2).strip()[:120]}"
                    ),
                    rule="heur:todo-marker",
                    effort_minutes=30,
                    tags=["todo-marker"] + (["stale"] if stale else []),
                )
            )
            if markers_found >= MAX_MARKERS:
                break
    return issues
