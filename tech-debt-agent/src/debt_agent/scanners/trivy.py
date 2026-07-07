"""Trivy scanner: CVEs in dependencies. Patch/minor bumps with a known fix are auto-fixable."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from ..models import FixRecipe, Issue, IssueType, Severity, Source

SEVERITY_MAP = {
    "CRITICAL": Severity.blocker,
    "HIGH": Severity.critical,
    "MEDIUM": Severity.major,
    "LOW": Severity.minor,
    "UNKNOWN": Severity.minor,
}


def _major(version: str) -> str | None:
    match = re.match(r"v?(\d+)", version or "")
    return match.group(1) if match else None


def _is_safe_bump(installed: str, fixed: str) -> bool:
    """Same major version -> treat as a low-risk semver-compatible bump."""
    installed_major, fixed_major = _major(installed), _major(fixed)
    return bool(installed_major and fixed_major and installed_major == fixed_major)


def scan(repo: Path) -> list[Issue]:
    try:
        result = subprocess.run(
            ["trivy", "fs", "--scanners", "vuln", "--format", "json", "-q", str(repo)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=1800,
        )
    except FileNotFoundError:
        print("[trivy] CLI not found, skipping (https://trivy.dev)")
        return []

    if result.returncode != 0 or not result.stdout.strip():
        print(f"[trivy] no output (exit {result.returncode}): {result.stderr[:200]}")
        return []

    data = json.loads(result.stdout)
    issues: list[Issue] = []
    for target in data.get("Results", []):
        file = target.get("Target", "unknown")
        for vuln in target.get("Vulnerabilities") or []:
            fixed = vuln.get("FixedVersion", "")
            installed = vuln.get("InstalledVersion", "")
            safe_bump = bool(fixed) and _is_safe_bump(installed, fixed)
            issues.append(
                Issue(
                    id=f"trivy-{vuln['VulnerabilityID']}-{vuln.get('PkgName', '')}",
                    source=Source.trivy,
                    type=IssueType.outdated_dep,
                    severity=SEVERITY_MAP.get(vuln.get("Severity", ""), Severity.minor),
                    file=file,
                    message=(
                        f"{vuln.get('PkgName')} {installed}: {vuln['VulnerabilityID']}"
                        f" ({vuln.get('Title', '')[:120]})"
                        + (f"; fixed in {fixed}" if fixed else "; no fix available")
                    ),
                    rule=vuln["VulnerabilityID"],
                    effort_minutes=10 if safe_bump else 60,
                    auto_fixable=safe_bump,
                    fix_recipe=FixRecipe.bump_dependency if safe_bump else None,
                    tags=["cve", vuln.get("PkgName", "")],
                )
            )
    return issues
