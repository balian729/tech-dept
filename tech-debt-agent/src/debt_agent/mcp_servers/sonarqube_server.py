"""MCP server exposing SonarQube to agents (SPECS §3.2).

Env: SONAR_HOST_URL, SONAR_TOKEN. Run: `sonarqube-mcp` or
`python -m debt_agent.mcp_servers.sonarqube_server` (stdio transport).
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from ..sonar_client import SonarClient, component_to_path

mcp = FastMCP("sonarqube")


def _client() -> SonarClient:
    return SonarClient()


@mcp.tool()
def get_issues(
    project_key: str,
    severities: list[str] | None = None,
    types: list[str] | None = None,
    resolved: bool = False,
) -> list[dict]:
    """Get SonarQube issues for a project.

    severities: subset of BLOCKER, CRITICAL, MAJOR, MINOR, INFO.
    types: subset of BUG, VULNERABILITY, CODE_SMELL.
    """
    issues = _client().issues(project_key, severities, types, resolved)
    return [
        {
            "key": i["key"],
            "rule": i.get("rule"),
            "severity": i.get("severity"),
            "type": i.get("type"),
            "file": component_to_path(i.get("component", "")),
            "line": i.get("line"),
            "message": i.get("message"),
            "effort": i.get("effort"),
            "tags": i.get("tags", []),
        }
        for i in issues
    ]


@mcp.tool()
def get_hotspots(project_key: str) -> list[dict]:
    """Get security hotspots for a project."""
    hotspots = _client().hotspots(project_key)
    return [
        {
            "key": h["key"],
            "category": h.get("securityCategory"),
            "vulnerability_probability": h.get("vulnerabilityProbability"),
            "file": component_to_path(h.get("component", "")),
            "line": h.get("line"),
            "message": h.get("message"),
        }
        for h in hotspots
    ]


@mcp.tool()
def get_measures(project_key: str, metrics: list[str] | None = None) -> list[dict]:
    """Get project metrics (default: sqale_index, code_smells, bugs, vulnerabilities,
    coverage, duplicated_lines_density, ncloc)."""
    return _client().measures(project_key, metrics)


@mcp.tool()
def get_quality_gate(project_key: str) -> dict:
    """Get the quality gate status (OK / ERROR) with failing conditions."""
    return _client().quality_gate(project_key)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
