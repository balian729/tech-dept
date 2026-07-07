"""Unified issue schema shared by scanners, triage, report, benchmark and MCP servers."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field


class Source(str, Enum):
    sonarqube = "sonarqube"
    semgrep = "semgrep"
    trivy = "trivy"
    gitleaks = "gitleaks"
    heuristic = "heuristic"


class IssueType(str, Enum):
    bug = "bug"
    code_smell = "code_smell"
    vulnerability = "vulnerability"
    outdated_dep = "outdated_dep"
    secret = "secret"
    test_debt = "test_debt"
    doc_debt = "doc_debt"


class Severity(str, Enum):
    blocker = "blocker"
    critical = "critical"
    major = "major"
    minor = "minor"


class Priority(str, Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class FixRecipe(str, Enum):
    remove_dead_code = "remove-dead-code"
    bump_dependency = "bump-dependency"
    replace_deprecated_api = "replace-deprecated-api"
    extract_secret_to_env = "extract-secret-to-env"
    add_missing_docstring = "add-missing-docstring"
    simplify_condition = "simplify-condition"
    dedupe_code = "dedupe-code"


class Issue(BaseModel):
    id: str
    source: Source
    type: IssueType
    severity: Severity
    file: str
    line: int | None = None
    message: str
    rule: str | None = None
    effort_minutes: int = 15
    auto_fixable: bool = False
    fix_recipe: FixRecipe | None = None
    priority: Priority | None = None
    score: float | None = None
    exposure: int | None = None
    tags: list[str] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)

    def fingerprint(self) -> str:
        """Dedup key: same file / line / type reported by several scanners is one problem."""
        raw = f"{self.file}|{self.line or 0}|{self.type.value}"
        return hashlib.sha1(raw.encode()).hexdigest()[:16]


class FixCluster(BaseModel):
    """A group of same-recipe issues that should be fixed in a single branch/PR."""

    id: str
    recipe: FixRecipe
    scope: str  # top-level directory the cluster lives in
    priority: Priority
    issues: list[Issue]

    @property
    def title(self) -> str:
        return f"[tech-debt] {self.recipe.value} in {self.scope} ({len(self.issues)} issues)"


class ScanResult(BaseModel):
    repo: str
    generated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    issues: list[Issue] = Field(default_factory=list)


SEVERITY_ORDER = [Severity.minor, Severity.major, Severity.critical, Severity.blocker]


def max_severity(a: Severity, b: Severity) -> Severity:
    return a if SEVERITY_ORDER.index(a) >= SEVERITY_ORDER.index(b) else b


def dedupe(issues: list[Issue]) -> list[Issue]:
    """Merge issues from different scanners that point at the same problem."""
    merged: dict[str, Issue] = {}
    for issue in issues:
        key = issue.fingerprint()
        if key not in merged:
            issue.sources = [issue.source]
            merged[key] = issue
            continue
        kept = merged[key]
        kept.severity = max_severity(kept.severity, issue.severity)
        if issue.source not in kept.sources:
            kept.sources.append(issue.source)
        if issue.auto_fixable and not kept.auto_fixable:
            kept.auto_fixable = True
            kept.fix_recipe = issue.fix_recipe
        kept.tags = sorted(set(kept.tags) | set(issue.tags))
    return list(merged.values())
