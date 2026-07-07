"""FastAPI app exposing the tech-debt pipeline to a frontend.

Endpoints (all JSON unless noted):
    GET  /health                          liveness + version
    GET  /meta                            enum vocabularies for filters/legends
    POST /scans                           start a scan job -> {job_id, status}
    GET  /scans                           list jobs (dashboard)
    GET  /scans/{id}                      job status + counts
    GET  /scans/{id}/issues               issues (filter: priority, type, auto_fixable)
    GET  /scans/{id}/clusters             auto-fix clusters (PR candidates)
    GET  /scans/{id}/report               report.md (text/markdown) or ?format=json
    DELETE /scans/{id}                     drop a job
    POST /scans/{id}/pr                    create a PR for a cluster (explicit action)

Run: `debt-agent-api` or `uvicorn debt_agent.api.app:app --reload`.
Env: DEBT_AGENT_API_OUT (job output dir), DEBT_AGENT_CORS (comma-separated origins),
     plus SONAR_*/OPENROUTER_* used by the pipeline.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse

from .. import __version__
from ..models import FixCluster, Issue
from ..pipeline import ScanOptions
from .jobs import JobStore
from .schemas import (
    JobRef, JobSummary, MetaResponse, PRRequest, PRResponse, ScanRequest,
)

OUT_DIR = Path(os.environ.get("DEBT_AGENT_API_OUT", "out/api"))
CORS_ORIGINS = [o.strip() for o in os.environ.get("DEBT_AGENT_CORS", "*").split(",") if o.strip()]

app = FastAPI(title="tech-debt-agent API", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

store = JobStore(OUT_DIR)


def _require_job(job_id: str):
    job = store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"job '{job_id}' not found")
    return job


def _summary(job) -> JobSummary:
    return JobSummary(
        id=job.id,
        repo=job.repo,
        status=job.status.value,
        created_at=job.created_at,
        finished_at=job.finished_at,
        error=job.error,
        counts=job.counts(),
    )


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.get("/meta", response_model=MetaResponse)
def meta() -> MetaResponse:
    return MetaResponse()


@app.post("/scans", response_model=JobRef, status_code=202)
def create_scan(req: ScanRequest) -> JobRef:
    if not Path(req.repo).exists():
        raise HTTPException(status_code=400, detail=f"repo path does not exist: {req.repo}")
    options = ScanOptions(
        sonar_project=req.sonar_project,
        semgrep_config=req.semgrep_config,
        semgrep=req.semgrep,
        trivy=req.trivy,
        gitleaks=req.gitleaks,
        heuristics=req.heuristics,
    )
    job = store.create(req.repo, options)
    store.start(job)
    return JobRef(job_id=job.id, status=job.status.value)


@app.get("/scans", response_model=list[JobSummary])
def list_scans() -> list[JobSummary]:
    return [_summary(j) for j in store.list()]


@app.get("/scans/{job_id}", response_model=JobSummary)
def get_scan(job_id: str) -> JobSummary:
    return _summary(_require_job(job_id))


@app.get("/scans/{job_id}/issues", response_model=list[Issue])
def get_issues(
    job_id: str,
    priority: str | None = Query(None),
    type: str | None = Query(None),
    auto_fixable: bool | None = Query(None),
) -> list[Issue]:
    job = _require_job(job_id)
    issues = job.issues
    if priority:
        issues = [i for i in issues if i.priority and i.priority.value == priority]
    if type:
        issues = [i for i in issues if i.type.value == type]
    if auto_fixable is not None:
        issues = [i for i in issues if i.auto_fixable == auto_fixable]
    return issues


@app.get("/scans/{job_id}/clusters", response_model=list[FixCluster])
def get_clusters(job_id: str) -> list[FixCluster]:
    return _require_job(job_id).clusters


@app.get("/scans/{job_id}/report")
def get_report(job_id: str, format: str = Query("markdown", pattern="^(markdown|json)$")):
    job = _require_job(job_id)
    if format == "json":
        path = job.out_dir / "debt-report.json"
        if not path.exists():
            raise HTTPException(status_code=404, detail="report not ready")
        return PlainTextResponse(path.read_text(encoding="utf-8"), media_type="application/json")
    path = job.out_dir / "debt-report.md"
    if not path.exists():
        raise HTTPException(status_code=404, detail="report not ready")
    return PlainTextResponse(path.read_text(encoding="utf-8"), media_type="text/markdown")


@app.delete("/scans/{job_id}", status_code=204)
def delete_scan(job_id: str) -> None:
    if not store.delete(job_id):
        raise HTTPException(status_code=404, detail=f"job '{job_id}' not found")


@app.post("/scans/{job_id}/pr", response_model=PRResponse)
def create_pr(job_id: str, req: PRRequest) -> PRResponse:
    """Create a PR for a cluster. The working tree must already contain the fix
    (applied by the fixer agent); this wraps git branch/commit/push + gh pr create."""
    from ..github_pr import create_fix_pr  # lazy: needs git/gh available

    job = _require_job(job_id)
    cluster = next((c for c in job.clusters if c.id == req.cluster_id), None)
    if cluster is None:
        raise HTTPException(status_code=404, detail=f"cluster '{req.cluster_id}' not found")

    template = Path(__file__).resolve().parents[3] / "templates" / "pr-body.md"
    try:
        url = create_fix_pr(
            repo=Path(job.repo),
            cluster=cluster,
            template_path=template,
            base=req.base,
            verification=req.verification,
            draft=req.draft,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return PRResponse(url=url)


def main() -> None:
    import uvicorn

    uvicorn.run(
        app,
        host=os.environ.get("DEBT_AGENT_API_HOST", "127.0.0.1"),
        port=int(os.environ.get("DEBT_AGENT_API_PORT", "8000")),
    )


if __name__ == "__main__":
    main()
