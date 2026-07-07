"""Semgrep SAST scanner (OSS rules + custom rules from rules/)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from ..models import Issue, IssueType, Severity, Source

SEVERITY_MAP = {
    "ERROR": Severity.critical,
    "WARNING": Severity.major,
    "INFO": Severity.minor,
}


def scan(repo: Path, config: str = "auto") -> list[Issue]:
    try:
        result = subprocess.run(
            ["semgrep", "scan", "--json", "--quiet", "--config", config, str(repo)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=1800,
        )
    except FileNotFoundError:
        print("[semgrep] CLI not found, skipping (pip install semgrep)")
        return []

    if not result.stdout.strip():
        print(f"[semgrep] no output (exit {result.returncode}): {result.stderr[:200]}")
        return []

    data = json.loads(result.stdout)
    issues: list[Issue] = []
    for item in data.get("results", []):
        extra = item.get("extra", {})
        metadata = extra.get("metadata", {})
        is_security = bool(metadata.get("cwe")) or "security" in str(
            metadata.get("category", "")
        )
        file = str(Path(item["path"]))
        try:
            file = str(Path(item["path"]).resolve().relative_to(repo.resolve()))
        except ValueError:
            pass
        issues.append(
            Issue(
                id=f"semgrep-{item['check_id']}-{item['start']['line']}",
                source=Source.semgrep,
                type=IssueType.vulnerability if is_security else IssueType.code_smell,
                severity=SEVERITY_MAP.get(extra.get("severity", ""), Severity.minor),
                file=file.replace("\\", "/"),
                line=item["start"]["line"],
                message=extra.get("message", item["check_id"]),
                rule=item["check_id"],
                tags=["semgrep"] + ([str(c) for c in metadata.get("cwe", [])[:3]]),
            )
        )
    return issues
