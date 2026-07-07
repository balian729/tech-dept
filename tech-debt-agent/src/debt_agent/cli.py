"""CLI entry point: debt-agent {scan|triage|pr|benchmark}.

Maps to SPECS §3.3 scripts: scan.py -> `debt-agent scan`, triage.py -> `debt-agent triage`,
create_pr.py -> `debt-agent pr`, benchmark.py -> `debt-agent benchmark`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .models import FixCluster, Issue, ScanResult
from .pipeline import ScanOptions, run_scanners
from .report import write_reports
from .triage import build_clusters, triage

TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"


def cmd_scan(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    options = ScanOptions(
        sonar_project=args.sonar_project,
        semgrep_config=args.semgrep_config,
        semgrep=not args.no_semgrep,
        trivy=not args.no_trivy,
        gitleaks=not args.no_gitleaks,
        heuristics=not args.no_heuristics,
    )
    issues = run_scanners(repo, options)

    result = ScanResult(repo=str(repo), issues=issues)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    print(f"[scan] {len(issues)} raw issues -> {out}")
    return 0


def cmd_triage(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    data = json.loads(Path(args.issues).read_text(encoding="utf-8"))
    raw = [Issue.model_validate(i) for i in data["issues"]]

    scored = triage(raw, repo)
    clusters = build_clusters(scored)
    paths = write_reports(scored, clusters, str(repo), Path(args.output_dir))

    auto = sum(1 for i in scored if i.auto_fixable)
    print(f"[triage] {len(raw)} raw -> {len(scored)} unique, auto-fixable: {auto}, "
          f"clusters: {len(clusters)}")
    for name, path in paths.items():
        print(f"[triage] {name}: {path}")
    return 0


def cmd_pr(args: argparse.Namespace) -> int:
    from .github_pr import create_fix_pr  # imported lazily: needs git/gh

    clusters_data = json.loads(Path(args.clusters).read_text(encoding="utf-8"))
    clusters = [FixCluster.model_validate(c) for c in clusters_data]
    cluster = next((c for c in clusters if c.id == args.cluster), None)
    if cluster is None:
        print(f"[pr] cluster '{args.cluster}' not found; available: "
              f"{', '.join(c.id for c in clusters)}", file=sys.stderr)
        return 1

    template = Path(args.template) if args.template else TEMPLATES_DIR / "pr-body.md"
    url = create_fix_pr(
        repo=Path(args.repo).resolve(),
        cluster=cluster,
        template_path=template,
        base=args.base,
        verification=args.verification,
        draft=args.draft,
    )
    print(f"[pr] created: {url}")
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    from .benchmark import run_benchmark

    result = run_benchmark(
        issues_path=Path(args.issues),
        repo=Path(args.repo).resolve(),
        sonar_project=args.sonar_project,
        ground_truth_path=Path(args.ground_truth) if args.ground_truth else None,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="debt-agent", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="run all scanners, produce issues.json")
    p_scan.add_argument("--repo", default=".")
    p_scan.add_argument("--sonar-project", help="SonarQube project key (skip if absent)")
    p_scan.add_argument("--semgrep-config", default="auto")
    p_scan.add_argument("--no-semgrep", action="store_true")
    p_scan.add_argument("--no-trivy", action="store_true")
    p_scan.add_argument("--no-gitleaks", action="store_true")
    p_scan.add_argument("--no-heuristics", action="store_true")
    p_scan.add_argument("-o", "--output", default="out/issues.json")
    p_scan.set_defaults(func=cmd_scan)

    p_triage = sub.add_parser("triage", help="dedupe, score, cluster, write reports")
    p_triage.add_argument("--repo", default=".")
    p_triage.add_argument("--issues", default="out/issues.json")
    p_triage.add_argument("-o", "--output-dir", default="out")
    p_triage.set_defaults(func=cmd_triage)

    p_pr = sub.add_parser("pr", help="turn current working-tree fix into a PR for a cluster")
    p_pr.add_argument("--repo", default=".")
    p_pr.add_argument("--clusters", default="out/clusters.json")
    p_pr.add_argument("--cluster", required=True, help="cluster id from clusters.json")
    p_pr.add_argument("--base", default="main")
    p_pr.add_argument("--template", help="path to pr-body.md template")
    p_pr.add_argument("--verification", default="scripts/verify_fix.sh passed locally")
    p_pr.add_argument("--draft", action="store_true")
    p_pr.set_defaults(func=cmd_pr)

    p_bench = sub.add_parser("benchmark", help="compute SPECS §5 metrics")
    p_bench.add_argument("--repo", default=".")
    p_bench.add_argument("--issues", default="out/issues.json")
    p_bench.add_argument("--sonar-project")
    p_bench.add_argument("--ground-truth", help="ground-truth json for the seeded repo")
    p_bench.set_defaults(func=cmd_benchmark)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
