"""Request/response DTOs for the HTTP API. Issue/FixCluster (pydantic) are reused
directly as response bodies, so the frontend gets typed contracts via OpenAPI."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..models import FixRecipe, IssueType, Priority, Severity


class ScanRequest(BaseModel):
    repo: str = Field(..., description="Absolute path to the repository to scan")
    sonar_project: str | None = Field(None, description="SonarQube project key")
    semgrep: bool = True
    trivy: bool = True
    gitleaks: bool = True
    heuristics: bool = True
    semgrep_config: str = "auto"


class JobRef(BaseModel):
    job_id: str
    status: str


class JobSummary(BaseModel):
    id: str
    repo: str
    status: str
    created_at: str
    finished_at: str | None = None
    error: str | None = None
    counts: dict


class PRRequest(BaseModel):
    cluster_id: str
    base: str = "main"
    verification: str = "scripts/verify_fix.sh passed locally"
    draft: bool = False


class PRResponse(BaseModel):
    url: str


class MetaResponse(BaseModel):
    """Enum vocabularies so the frontend builds filters/legends without hardcoding."""

    priorities: list[str] = Field(default_factory=lambda: [p.value for p in Priority])
    severities: list[str] = Field(default_factory=lambda: [s.value for s in Severity])
    types: list[str] = Field(default_factory=lambda: [t.value for t in IssueType])
    recipes: list[str] = Field(default_factory=lambda: [r.value for r in FixRecipe])
