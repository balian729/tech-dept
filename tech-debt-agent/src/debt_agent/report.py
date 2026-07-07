"""Rendering of debt-report.md / debt-report.json / clusters.json."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .models import FixCluster, Issue, Priority

PRIORITY_LABEL = {
    Priority.P0: "P0 — критично (security / blocker в горячем коде)",
    Priority.P1: "P1 — высокий приоритет",
    Priority.P2: "P2 — типовой долг",
    Priority.P3: "P3 — косметика / документация",
}


def _issue_row(issue: Issue) -> str:
    location = f"`{issue.file}:{issue.line}`" if issue.line else f"`{issue.file}`"
    fix = issue.fix_recipe.value if issue.fix_recipe else ("manual" if not issue.auto_fixable else "")
    message = issue.message.replace("|", "\\|")[:140]
    return (
        f"| {location} | {issue.type.value} | {issue.severity.value} "
        f"| {issue.score or 0:.2f} | {fix or 'manual'} | {message} |"
    )


def render_markdown(issues: list[Issue], clusters: list[FixCluster], repo: str) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    auto = [i for i in issues if i.auto_fixable]
    lines = [
        "# Отчёт по техническому долгу",
        "",
        f"- **Репозиторий:** `{repo}`",
        f"- **Дата:** {now}",
        f"- **Всего проблем:** {len(issues)}, из них auto-fixable: {len(auto)}",
        f"- **Кластеров для авто-PR:** {len(clusters)}",
        "",
        "## Сводка по приоритетам",
        "",
        "| Приоритет | Кол-во | Auto-fixable |",
        "|---|---:|---:|",
    ]
    for priority in Priority:
        group = [i for i in issues if i.priority == priority]
        lines.append(
            f"| {priority.value} | {len(group)} | {sum(1 for i in group if i.auto_fixable)} |"
        )

    for priority in Priority:
        group = [i for i in issues if i.priority == priority]
        if not group:
            continue
        lines += [
            "",
            f"## {PRIORITY_LABEL[priority]}",
            "",
            "| Где | Тип | Severity | Score | Фикс | Описание |",
            "|---|---|---|---:|---|---|",
        ]
        lines += [_issue_row(issue) for issue in group]

    if clusters:
        lines += [
            "",
            "## Кластеры авто-фиксов (кандидаты в PR)",
            "",
            "| Cluster ID | Рецепт | Scope | Приоритет | Issues |",
            "|---|---|---|---|---:|",
        ]
        lines += [
            f"| `{c.id}` | {c.recipe.value} | `{c.scope}` | {c.priority.value} | {len(c.issues)} |"
            for c in clusters
        ]
    return "\n".join(lines) + "\n"


def write_reports(
    issues: list[Issue],
    clusters: list[FixCluster],
    repo: str,
    out_dir: Path,
) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": out_dir / "debt-report.json",
        "md": out_dir / "debt-report.md",
        "clusters": out_dir / "clusters.json",
    }
    paths["json"].write_text(
        json.dumps(
            {"repo": repo, "issues": [i.model_dump(mode="json") for i in issues]},
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    paths["md"].write_text(render_markdown(issues, clusters, repo), encoding="utf-8")
    paths["clusters"].write_text(
        json.dumps([c.model_dump(mode="json") for c in clusters], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return paths
