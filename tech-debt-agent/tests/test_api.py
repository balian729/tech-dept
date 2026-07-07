"""API tests via FastAPI TestClient. Jobs run synchronously (monkeypatched) with only
the heuristics scanner, so no external tools or network are needed."""

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from debt_agent.api import app as app_module


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    src.mkdir()
    (src / "app.py").write_text(
        "import os\n# TODO: legacy hack to remove\nx = 1\n", encoding="utf-8"
    )
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=False)
    return tmp_path


@pytest.fixture()
def client(monkeypatch, tmp_path: Path) -> TestClient:
    # Run scan jobs synchronously so tests don't poll a background thread.
    monkeypatch.setattr(app_module.store, "start", app_module.store.run_sync)
    return TestClient(app_module.app)


def test_health_and_meta(client: TestClient):
    assert client.get("/health").json()["status"] == "ok"
    meta = client.get("/meta").json()
    assert "P0" in meta["priorities"]
    assert "remove-dead-code" in meta["recipes"]


def test_scan_lifecycle(client: TestClient, repo: Path):
    resp = client.post(
        "/scans",
        json={"repo": str(repo), "semgrep": False, "trivy": False, "gitleaks": False},
    )
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]

    status = client.get(f"/scans/{job_id}").json()
    assert status["status"] == "done"
    assert status["counts"]["issues"] >= 1

    issues = client.get(f"/scans/{job_id}/issues").json()
    assert any("TODO" in i["message"] for i in issues)

    report = client.get(f"/scans/{job_id}/report")
    assert report.headers["content-type"].startswith("text/markdown")
    assert "технич" in report.text.lower()

    assert client.get(f"/scans/{job_id}/report", params={"format": "json"}).status_code == 200


def test_unknown_job_404(client: TestClient):
    assert client.get("/scans/deadbeef").status_code == 404


def test_bad_repo_path_400(client: TestClient):
    resp = client.post("/scans", json={"repo": "/no/such/path"})
    assert resp.status_code == 400
