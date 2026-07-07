"""Triage: dedup, auto-fixable detection, priority scoring (SPECS §4), clustering.

    priority_score = impact * exposure / effort
"""

from __future__ import annotations

import re
from pathlib import Path

from . import gitinfo
from .models import FixCluster, FixRecipe, Issue, IssueType, Priority, Severity, dedupe

IMPACT_BY_SEVERITY = {
    Severity.blocker: 5,
    Severity.critical: 4,
    Severity.major: 3,
    Severity.minor: 2,
}

TYPE_WEIGHT = {
    IssueType.secret: 1.4,
    IssueType.vulnerability: 1.3,
    IssueType.bug: 1.15,
    IssueType.outdated_dep: 1.1,
}

P1_SCORE = 1.0
P2_SCORE = 0.3

# Rule -> recipe mapping for the auto-fix catalog (SPECS §3.5).
# Sonar rule keys are language-prefixed (python:S1128), so we match on the S-id suffix.
_SONAR_RECIPES = {
    "S1128": FixRecipe.remove_dead_code,   # unused imports
    "S1481": FixRecipe.remove_dead_code,   # unused local variables
    "S125": FixRecipe.remove_dead_code,    # commented-out code
    "S1854": FixRecipe.remove_dead_code,   # dead stores
    "S1125": FixRecipe.simplify_condition, # boolean literal in condition
    "S3776": None,                         # cognitive complexity: report-only
}

_MESSAGE_RECIPES: list[tuple[re.Pattern, FixRecipe]] = [
    (re.compile(r"unused import|imported but unused", re.I), FixRecipe.remove_dead_code),
    (re.compile(r"deprecat", re.I), FixRecipe.replace_deprecated_api),
    (re.compile(r"missing (a )?docstring", re.I), FixRecipe.add_missing_docstring),
    (re.compile(r"duplicat", re.I), FixRecipe.dedupe_code),
]

# dedupe-code touches structure, keep it manual by default (SPECS: medium risk).
_MANUAL_RECIPES = {FixRecipe.dedupe_code}


def detect_recipe(issue: Issue) -> FixRecipe | None:
    if issue.fix_recipe:
        return issue.fix_recipe
    if issue.rule:
        sonar_id = issue.rule.split(":")[-1]
        if sonar_id in _SONAR_RECIPES:
            return _SONAR_RECIPES[sonar_id]
    for pattern, recipe in _MESSAGE_RECIPES:
        if pattern.search(issue.message):
            return recipe
    return None


def score_issue(issue: Issue, repo: Path) -> Issue:
    issue.exposure = gitinfo.exposure(repo, issue.file) if issue.file else 1
    impact = min(5.0, IMPACT_BY_SEVERITY[issue.severity] * TYPE_WEIGHT.get(issue.type, 1.0))
    issue.score = round(impact * issue.exposure / max(issue.effort_minutes, 5), 3)

    recipe = detect_recipe(issue)
    if recipe and recipe not in _MANUAL_RECIPES:
        issue.fix_recipe = recipe
        issue.auto_fixable = True
    elif recipe:
        issue.fix_recipe = recipe  # known recipe, but manual-only

    security = issue.type in (IssueType.secret, IssueType.vulnerability)
    if (security and issue.severity in (Severity.blocker, Severity.critical)
            and issue.exposure >= 2) or issue.severity == Severity.blocker:
        issue.priority = Priority.P0
    elif issue.score >= P1_SCORE or (security and issue.severity == Severity.critical):
        issue.priority = Priority.P1
    elif issue.score >= P2_SCORE or issue.auto_fixable:
        issue.priority = Priority.P2
    else:
        issue.priority = Priority.P3
    return issue


def triage(issues: list[Issue], repo: Path) -> list[Issue]:
    unique = dedupe(issues)
    scored = [score_issue(issue, repo) for issue in unique]
    order = {Priority.P0: 0, Priority.P1: 1, Priority.P2: 2, Priority.P3: 3}
    scored.sort(key=lambda i: (order[i.priority], -(i.score or 0)))
    return scored


def _scope(file: str) -> str:
    parts = file.replace("\\", "/").split("/")
    return parts[0] if len(parts) > 1 else "."


def build_clusters(issues: list[Issue], max_issues_per_cluster: int = 20) -> list[FixCluster]:
    """One cluster = one recipe within one top-level directory = one future PR."""
    groups: dict[tuple[FixRecipe, str], list[Issue]] = {}
    for issue in issues:
        if not issue.auto_fixable or not issue.fix_recipe:
            continue
        key = (issue.fix_recipe, _scope(issue.file))
        groups.setdefault(key, []).append(issue)

    order = {Priority.P0: 0, Priority.P1: 1, Priority.P2: 2, Priority.P3: 3}
    clusters: list[FixCluster] = []
    for (recipe, scope), members in groups.items():
        members = members[:max_issues_per_cluster]
        top_priority = min((i.priority or Priority.P3 for i in members), key=lambda p: order[p])
        safe_scope = re.sub(r"[^a-zA-Z0-9_.-]", "-", scope)
        clusters.append(
            FixCluster(
                id=f"{recipe.value}--{safe_scope}",
                recipe=recipe,
                scope=scope,
                priority=top_priority,
                issues=members,
            )
        )
    clusters.sort(key=lambda c: (order[c.priority], -len(c.issues)))
    return clusters
