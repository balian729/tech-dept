"""SonarQube scanner: pulls open issues for a project and maps them to the unified schema."""

from __future__ import annotations

from pathlib import Path

from ..models import Issue, IssueType, Severity, Source
from ..sonar_client import SonarClient, component_to_path, parse_effort

TYPE_MAP = {
    "BUG": IssueType.bug,
    "VULNERABILITY": IssueType.vulnerability,
    "CODE_SMELL": IssueType.code_smell,
}

SEVERITY_MAP = {
    "BLOCKER": Severity.blocker,
    "CRITICAL": Severity.critical,
    "MAJOR": Severity.major,
    "MINOR": Severity.minor,
    "INFO": Severity.minor,
}


def scan(repo: Path, project_key: str, client: SonarClient | None = None) -> list[Issue]:
    client = client or SonarClient()
    issues: list[Issue] = []
    for raw in client.issues(project_key):
        issues.append(
            Issue(
                id=f"sq-{raw['key']}",
                source=Source.sonarqube,
                type=TYPE_MAP.get(raw.get("type", ""), IssueType.code_smell),
                severity=SEVERITY_MAP.get(raw.get("severity", ""), Severity.minor),
                file=component_to_path(raw.get("component", "")),
                line=raw.get("line"),
                message=raw.get("message", ""),
                rule=raw.get("rule"),
                effort_minutes=parse_effort(raw.get("effort")),
                tags=raw.get("tags", []),
            )
        )
    return issues
