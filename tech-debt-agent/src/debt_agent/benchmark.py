"""Benchmark metrics (SPECS §5):

- debt coverage vs SonarQube baseline
- PR acceptance rate ("accepted without edits" ~ merged with a single commit)
- precision/recall against a ground-truth file for the seeded demo repo
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .models import Issue
from .scanners.sonarqube import scan as sonar_scan

LINE_TOLERANCE = 3


def _match(file: str, line: int | None, candidates: list[Issue]) -> bool:
    for issue in candidates:
        if issue.file != file:
            continue
        if line is None or issue.line is None:
            return True
        if abs(issue.line - line) <= LINE_TOLERANCE:
            return True
    return False


def coverage_vs_baseline(our: list[Issue], baseline: list[Issue]) -> dict:
    """Share of SonarQube baseline issues that our report also found (target >= 90%)."""
    by_file: dict[str, list[Issue]] = {}
    for issue in our:
        by_file.setdefault(issue.file, []).append(issue)

    covered = sum(
        1 for b in baseline if _match(b.file, b.line, by_file.get(b.file, []))
    )
    extra = len(our) - sum(
        1
        for o in our
        if _match(o.file, o.line, [b for b in baseline if b.file == o.file])
    )
    return {
        "baseline_total": len(baseline),
        "covered": covered,
        "coverage_pct": round(100 * covered / len(baseline), 1) if baseline else 100.0,
        "found_beyond_baseline": extra,
    }


def against_ground_truth(our: list[Issue], ground_truth: list[dict]) -> dict:
    """ground_truth: [{"file": ..., "line": ..., "type": ...}, ...] for the seeded repo."""
    by_file: dict[str, list[Issue]] = {}
    for issue in our:
        by_file.setdefault(issue.file, []).append(issue)

    found = sum(
        1 for gt in ground_truth
        if _match(gt["file"], gt.get("line"), by_file.get(gt["file"], []))
    )
    recall = 100 * found / len(ground_truth) if ground_truth else 100.0
    return {"ground_truth_total": len(ground_truth), "found": found, "recall_pct": round(recall, 1)}


def pr_acceptance(repo: Path) -> dict:
    """Accepted-without-edits = merged PR that still has exactly one commit (the bot's)."""
    result = subprocess.run(
        [
            "gh", "pr", "list",
            "--label", "auto-fix",
            "--state", "all",
            "--json", "number,state,commits,title",
            "--limit", "200",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        return {"error": result.stderr.strip()[:300]}

    prs = json.loads(result.stdout or "[]")
    closed = [p for p in prs if p["state"] in ("MERGED", "CLOSED")]
    accepted_clean = [
        p for p in prs if p["state"] == "MERGED" and len(p.get("commits", [])) == 1
    ]
    total = len(closed)
    return {
        "prs_total": len(prs),
        "prs_decided": total,
        "merged_without_edits": len(accepted_clean),
        "acceptance_pct": round(100 * len(accepted_clean) / total, 1) if total else None,
    }


def run_benchmark(
    issues_path: Path,
    repo: Path,
    sonar_project: str | None = None,
    ground_truth_path: Path | None = None,
) -> dict:
    data = json.loads(issues_path.read_text(encoding="utf-8"))
    our = [Issue.model_validate(i) for i in data["issues"]]

    result: dict = {"our_issues": len(our)}
    if sonar_project:
        baseline = sonar_scan(repo, sonar_project)
        result["coverage_vs_sonarqube"] = coverage_vs_baseline(our, baseline)
    if ground_truth_path and ground_truth_path.exists():
        gt = json.loads(ground_truth_path.read_text(encoding="utf-8"))
        result["ground_truth"] = against_ground_truth(our, gt)
    result["pr_acceptance"] = pr_acceptance(repo)
    return result
