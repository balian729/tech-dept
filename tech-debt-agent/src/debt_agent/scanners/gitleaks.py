"""Gitleaks scanner: hardcoded secrets. Always high priority, recipe = extract-secret-to-env."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from ..models import FixRecipe, Issue, IssueType, Severity, Source


def scan(repo: Path) -> list[Issue]:
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w") as tmp:
        report_path = tmp.name
    try:
        subprocess.run(
            [
                "gitleaks", "detect",
                "--source", str(repo),
                "--report-format", "json",
                "--report-path", report_path,
                "--no-banner",
                "--exit-code", "0",
            ],
            capture_output=True,
            text=True,
            timeout=900,
        )
    except FileNotFoundError:
        print("[gitleaks] CLI not found, skipping (https://github.com/gitleaks/gitleaks)")
        return []

    try:
        findings = json.loads(Path(report_path).read_text(encoding="utf-8") or "[]")
    except (OSError, json.JSONDecodeError):
        return []
    finally:
        Path(report_path).unlink(missing_ok=True)

    issues: list[Issue] = []
    for item in findings:
        issues.append(
            Issue(
                id=f"gitleaks-{item.get('RuleID')}-{item.get('File')}-{item.get('StartLine')}",
                source=Source.gitleaks,
                type=IssueType.secret,
                severity=Severity.critical,
                file=str(item.get("File", "")).replace("\\", "/"),
                line=item.get("StartLine"),
                message=f"Hardcoded secret ({item.get('RuleID')}): {item.get('Description', '')}",
                rule=item.get("RuleID"),
                effort_minutes=20,
                auto_fixable=True,
                fix_recipe=FixRecipe.extract_secret_to_env,
                tags=["secret"],
            )
        )
    return issues
