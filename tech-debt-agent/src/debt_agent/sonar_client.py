"""Thin SonarQube REST client, shared by the scanner, the benchmark and the MCP server."""

from __future__ import annotations

import re

import requests

from .config import SonarConfig

PAGE_SIZE = 500
API_MAX_RESULTS = 10_000  # SonarQube hard limit for issues/search


class SonarClient:
    def __init__(self, config: SonarConfig | None = None):
        self.config = config or SonarConfig.from_env()
        self.session = requests.Session()
        if self.config.token:
            self.session.auth = (self.config.token, "")

    def _get(self, path: str, **params) -> dict:
        params = {k: v for k, v in params.items() if v is not None}
        response = self.session.get(f"{self.config.host}{path}", params=params, timeout=60)
        response.raise_for_status()
        return response.json()

    def _paginate(self, path: str, items_key: str, **params) -> list[dict]:
        items: list[dict] = []
        page = 1
        while True:
            data = self._get(path, ps=PAGE_SIZE, p=page, **params)
            items.extend(data.get(items_key, []))
            total = min(data.get("paging", {}).get("total", 0), API_MAX_RESULTS)
            if page * PAGE_SIZE >= total:
                return items
            page += 1

    def issues(
        self,
        project_key: str,
        severities: list[str] | None = None,
        types: list[str] | None = None,
        resolved: bool = False,
    ) -> list[dict]:
        return self._paginate(
            "/api/issues/search",
            "issues",
            componentKeys=project_key,
            severities=",".join(severities) if severities else None,
            types=",".join(types) if types else None,
            resolved=str(resolved).lower(),
        )

    def hotspots(self, project_key: str) -> list[dict]:
        return self._paginate("/api/hotspots/search", "hotspots", projectKey=project_key)

    def measures(self, project_key: str, metrics: list[str] | None = None) -> list[dict]:
        metrics = metrics or [
            "sqale_index", "code_smells", "bugs", "vulnerabilities",
            "coverage", "duplicated_lines_density", "ncloc",
        ]
        data = self._get(
            "/api/measures/component",
            component=project_key,
            metricKeys=",".join(metrics),
        )
        return data.get("component", {}).get("measures", [])

    def quality_gate(self, project_key: str) -> dict:
        data = self._get("/api/qualitygates/project_status", projectKey=project_key)
        return data.get("projectStatus", {})


def parse_effort(effort: str | None) -> int:
    """SonarQube effort like '1h30min' / '15min' / '2d' -> minutes."""
    if not effort:
        return 15
    minutes = 0
    for value, unit in re.findall(r"(\d+)\s*(d|h|min)", effort):
        minutes += int(value) * {"d": 480, "h": 60, "min": 1}[unit]
    return minutes or 15


def component_to_path(component: str) -> str:
    """SonarQube component key 'project:src/foo.py' -> 'src/foo.py'."""
    return component.split(":", 1)[1] if ":" in component else component
