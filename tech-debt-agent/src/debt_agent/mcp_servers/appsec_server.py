"""MCP server wrapping AppSec CLIs — Semgrep (SAST), Trivy (deps/CVE), gitleaks (secrets).

All tools return issues in the unified schema (SPECS §3.3). Run: `appsec-mcp` or
`python -m debt_agent.mcp_servers.appsec_server` (stdio transport).
"""

from __future__ import annotations

from pathlib import Path

from mcp.server.fastmcp import FastMCP

from ..scanners import gitleaks, semgrep, trivy

mcp = FastMCP("appsec")


@mcp.tool()
def semgrep_scan(path: str, config: str = "auto") -> list[dict]:
    """Run Semgrep SAST on a directory. config: 'auto', a registry ruleset
    like 'p/security-audit', or a path to local rules."""
    issues = semgrep.scan(Path(path), config=config)
    return [i.model_dump(mode="json") for i in issues]


@mcp.tool()
def trivy_scan_deps(path: str) -> list[dict]:
    """Scan dependency manifests/lockfiles for known CVEs with Trivy.
    Issues with a same-major fixed version are marked auto_fixable (bump-dependency)."""
    issues = trivy.scan(Path(path))
    return [i.model_dump(mode="json") for i in issues]


@mcp.tool()
def secrets_scan(path: str) -> list[dict]:
    """Detect hardcoded secrets with gitleaks. All findings are critical,
    recipe extract-secret-to-env."""
    issues = gitleaks.scan(Path(path))
    return [i.model_dump(mode="json") for i in issues]


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
