"""In-memory async job registry for long-running scans.

A scan (SonarQube + semgrep + ...) takes minutes, so the API can't answer it in one
blocking request. A POST creates a Job that runs in a background thread; the frontend
polls the job until status is `done`, then reads issues/clusters/report. For the
hackathon this lives in-process; swap JobStore for a real queue (Celery/RQ) later.
"""

from __future__ import annotations

import threading
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from ..models import FixCluster, Issue
from ..pipeline import PipelineResult, ScanOptions, run_full


class JobStatus(str, Enum):
    pending = "pending"
    running = "running"
    done = "done"
    error = "error"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Job:
    id: str
    repo: str
    options: ScanOptions
    out_dir: Path
    status: JobStatus = JobStatus.pending
    created_at: str = field(default_factory=_now)
    finished_at: str | None = None
    error: str | None = None
    log: list[str] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    clusters: list[FixCluster] = field(default_factory=list)

    def counts(self) -> dict:
        by_priority: dict[str, int] = {}
        for issue in self.issues:
            key = issue.priority.value if issue.priority else "unscored"
            by_priority[key] = by_priority.get(key, 0) + 1
        return {
            "issues": len(self.issues),
            "auto_fixable": sum(1 for i in self.issues if i.auto_fixable),
            "clusters": len(self.clusters),
            "by_priority": by_priority,
        }


class JobStore:
    def __init__(self, base_dir: Path):
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def create(self, repo: str, options: ScanOptions) -> Job:
        job_id = uuid.uuid4().hex[:12]
        job = Job(
            id=job_id,
            repo=repo,
            options=options,
            out_dir=self.base_dir / job_id,
        )
        with self._lock:
            self._jobs[job_id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def list(self) -> list[Job]:
        return sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)

    def delete(self, job_id: str) -> bool:
        with self._lock:
            return self._jobs.pop(job_id, None) is not None

    def start(self, job: Job) -> None:
        """Run the pipeline in a background thread (non-blocking for the request)."""
        thread = threading.Thread(target=self._run, args=(job,), daemon=True)
        thread.start()

    def run_sync(self, job: Job) -> None:
        """Synchronous variant — used by tests to avoid polling."""
        self._run(job)

    def _run(self, job: Job) -> None:
        job.status = JobStatus.running
        try:
            result: PipelineResult = run_full(
                Path(job.repo), job.options, job.out_dir, log=job.log.append
            )
            job.issues = result.issues
            job.clusters = result.clusters
            job.status = JobStatus.done
        except Exception as exc:  # keep the API alive; report the failure to the UI
            job.status = JobStatus.error
            job.error = f"{type(exc).__name__}: {exc}"
            job.log.append(traceback.format_exc())
        finally:
            job.finished_at = _now()
