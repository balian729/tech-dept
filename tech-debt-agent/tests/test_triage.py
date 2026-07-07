"""Smoke tests for the pure-Python core: models, dedup, scoring, clustering, reports."""

from pathlib import Path

from debt_agent.models import (
    FixRecipe, Issue, IssueType, Priority, Severity, Source, dedupe,
)
from debt_agent.report import render_markdown
from debt_agent.triage import build_clusters, detect_recipe, triage


def make_issue(**overrides) -> Issue:
    base = dict(
        id="sq-1",
        source=Source.sonarqube,
        type=IssueType.code_smell,
        severity=Severity.major,
        file="src/app.py",
        line=10,
        message="Remove this unused import of 'os'.",
        rule="python:S1128",
    )
    base.update(overrides)
    return Issue(**base)


def test_dedupe_merges_same_location():
    a = make_issue(id="sq-1", severity=Severity.minor)
    b = make_issue(id="semgrep-x", source=Source.semgrep, severity=Severity.critical)
    merged = dedupe([a, b])
    assert len(merged) == 1
    assert merged[0].severity == Severity.critical
    assert set(merged[0].sources) == {Source.sonarqube, Source.semgrep}


def test_recipe_detection_from_sonar_rule_and_message():
    assert detect_recipe(make_issue()) == FixRecipe.remove_dead_code
    assert detect_recipe(
        make_issue(rule=None, message="'foo' is deprecated, use 'bar'")
    ) == FixRecipe.replace_deprecated_api
    assert detect_recipe(make_issue(rule=None, message="something else")) is None


def test_triage_priorities(tmp_path: Path):
    secret = make_issue(
        id="gl-1", type=IssueType.secret, severity=Severity.blocker,
        source=Source.gitleaks, file="src/config.py", line=5,
        message="Hardcoded secret", rule="generic-api-key",
    )
    cosmetic = make_issue(
        id="sq-2", severity=Severity.minor, file="docs/old.py", line=1,
        message="misc", rule=None, effort_minutes=120,
    )
    scored = triage([secret, cosmetic, make_issue()], tmp_path)
    assert scored[0].priority == Priority.P0  # blocker secret first
    assert scored[-1].priority in (Priority.P2, Priority.P3)
    assert all(i.score is not None for i in scored)


def test_clusters_group_by_recipe_and_scope(tmp_path: Path):
    issues = triage(
        [
            make_issue(id="a", file="src/a.py"),
            make_issue(id="b", file="src/b.py", line=20),
            make_issue(id="c", file="lib/c.py", line=30),
        ],
        tmp_path,
    )
    clusters = build_clusters(issues)
    assert {c.id for c in clusters} == {
        "remove-dead-code--src",
        "remove-dead-code--lib",
    }
    assert all(c.recipe == FixRecipe.remove_dead_code for c in clusters)


def test_markdown_report_renders(tmp_path: Path):
    issues = triage([make_issue()], tmp_path)
    md = render_markdown(issues, build_clusters(issues), "demo-repo")
    assert "Отчёт по техническому долгу" in md
    assert "src/app.py:10" in md
    assert "remove-dead-code" in md
