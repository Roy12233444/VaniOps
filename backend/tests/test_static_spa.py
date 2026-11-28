"""Tests for unified FastAPI static SPA & AudioWorklet serving."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "test_spa.db"
    cfg = Settings(
        db_path=str(db_file),
        supervisor_token="SUP-TEST-123",
    )
    app = create_app(db_path=str(db_file), settings=cfg)
    return TestClient(app)


def test_spa_root_serves_built_frontend(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        res = client.get("/")
        assert res.status_code == 200
        assert "text/html" in res.headers.get("content-type", "")
        assert "VaniOps" in res.text


def test_worklet_static_file_served(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        res = client.get("/worklets/mic-processor.js")
        assert res.status_code == 200
        ctype = res.headers.get("content-type", "")
        assert "javascript" in ctype or "ecmascript" in ctype


def test_unknown_api_route_returns_json_404_not_spa(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        res = client.get("/api/does-not-exist")
        assert res.status_code == 404
        assert res.json()["detail"]["code"] == "NOT_FOUND"


def test_spa_deep_link_and_traversal_stay_inside_dist(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        deep = client.get("/ledger")
        assert deep.status_code == 200
        assert "text/html" in deep.headers.get("content-type", "")

        probe = client.get("/..%2f.env.example")
        assert probe.status_code in (200, 404)
        assert "GEMINI_API_KEY" not in probe.text
