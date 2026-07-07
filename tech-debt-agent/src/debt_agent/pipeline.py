"""Shared scan/triage orchestration used by both the CLI and the HTTP API,
so there is a single source of truth for "run the scanners and produce a report"."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .models import FixCluster, Issue
from .report import write_reports
from .scanners import gitleaks, heuristics, semgrep, sonarqube, trivy
from .triage import build_clusters, triage


@dataclass
class ScanOptions:
    sonar_project: str | None = None
    semgrep_config: str = "auto"
    semgrep: bool = True
    trivy: bool = True
    gitleaks: bool = True
    heuristics: bool = True


@dataclass
class PipelineResult:
    issues: list[Issue]
    clusters: list[FixCluster]
    paths: dict[str, Path]


def run_scanners(repo: Path, opts: ScanOptions, log=print) -> list[Issue]:
    issues: list[Issue] = []
    if opts.sonar_project:
        log(f"[scan] sonarqube project={opts.sonar_project}")
        issues += sonarqube.scan(repo, opts.sonar_project)
    if opts.semgrep:
        log(f"[scan] semgrep config={opts.semgrep_config}")
        issues += semgrep.scan(repo, config=opts.semgrep_config)
    if opts.trivy:
        log("[scan] trivy")
        issues += trivy.scan(repo)
    if opts.gitleaks:
        log("[scan] gitleaks")
        issues += gitleaks.scan(repo)
    if opts.heuristics:
        log("[scan] heuristics (TODO markers, god-files)")
        issues += heuristics.scan(repo)
    return issues


def run_full(repo: Path, opts: ScanOptions, out_dir: Path, log=print) -> PipelineResult:
    """scan -> triage -> cluster -> write reports. Returns issues, clusters and file paths."""
    raw = run_scanners(repo, opts, log=log)
    scored = triage(raw, repo)
    clusters = build_clusters(scored)
    paths = write_reports(scored, clusters, str(repo), out_dir)
    log(f"[pipeline] {len(raw)} raw -> {len(scored)} unique, clusters: {len(clusters)}")
    return PipelineResult(issues=scored, clusters=clusters, paths=paths)
