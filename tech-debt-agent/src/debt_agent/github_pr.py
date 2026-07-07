"""Branch/commit/PR automation on top of git + GitHub CLI (gh).

Flow (SPECS §2, step 5): the fixer agent has already modified the working tree
for one cluster; this module turns that into a labeled PR with a templated body.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from .config import MAX_PR_DIFF_LINES
from .models import FixCluster

PR_LABELS = ["tech-debt", "auto-fix"]


def _run(cmd: list[str], cwd: Path) -> str:
    result = subprocess.run(
        cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if result.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed:\n{result.stderr.strip()}")
    return result.stdout.strip()


def diff_size(repo: Path) -> int:
    """Changed lines (added + removed) in the working tree, staged or not."""
    total = 0
    for scope in ([], ["--cached"]):
        out = _run(["git", "diff", "--numstat", *scope], repo)
        for row in out.splitlines():
            parts = row.split("\t")
            if len(parts) >= 2:
                total += sum(int(p) for p in parts[:2] if p.isdigit())
    return total


def render_pr_body(template_path: Path, cluster: FixCluster, verification: str) -> str:
    issues_table = "\n".join(
        f"| `{i.file}:{i.line or '-'}` | {i.severity.value} | {i.message[:100]} |"
        for i in cluster.issues
    )
    template = template_path.read_text(encoding="utf-8")
    return (
        template
        .replace("{{title}}", cluster.title)
        .replace("{{recipe}}", cluster.recipe.value)
        .replace("{{priority}}", cluster.priority.value)
        .replace("{{issue_count}}", str(len(cluster.issues)))
        .replace("{{issues_table}}", issues_table)
        .replace("{{verification}}", verification)
    )


def create_fix_pr(
    repo: Path,
    cluster: FixCluster,
    template_path: Path,
    base: str = "main",
    verification: str = "verify_fix.sh passed locally",
    draft: bool = False,
) -> str:
    """Create branch + commit + push + PR for the current working-tree changes. Returns PR URL."""
    if not _run(["git", "status", "--porcelain"], repo):
        raise RuntimeError("Working tree is clean — nothing to turn into a PR")

    size = diff_size(repo)
    if size > MAX_PR_DIFF_LINES:
        raise RuntimeError(
            f"Diff is {size} lines, guardrail is {MAX_PR_DIFF_LINES} "
            f"(SPECS §3.1) — split the cluster"
        )

    branch = f"debt/{cluster.id}"
    _run(["git", "checkout", "-b", branch], repo)
    _run(["git", "add", "-A"], repo)
    _run(["git", "commit", "-m", cluster.title], repo)
    _run(["git", "push", "-u", "origin", branch], repo)

    body = render_pr_body(template_path, cluster, verification)
    with tempfile.NamedTemporaryFile(
        "w", suffix=".md", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(body)
        body_file = tmp.name

    cmd = [
        "gh", "pr", "create",
        "--title", cluster.title,
        "--body-file", body_file,
        "--base", base,
        "--head", branch,
    ]
    for label in PR_LABELS + [cluster.priority.value]:
        cmd += ["--label", label]
    if draft:
        cmd.append("--draft")
    url = _run(cmd, repo)
    Path(body_file).unlink(missing_ok=True)
    return url
