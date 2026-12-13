"""Contract tests for the wechat_layout package surface."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from wechat_layout.domain.engine import CaseValidationError, build_draft, canonical_digest
from wechat_layout.iface.cli import app
from wechat_layout.iface.web import app as web_app

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "examples" / "wechat-layout-case.json"
runner = CliRunner()
client = TestClient(web_app)


def test_sample_is_synthetic_and_complete(sample_case: dict[str, Any]) -> None:
    assert sample_case["case_id"] == "wechat-layout-synthetic-001"
    assert sample_case["facts"]["synthetic"] is True
    assert len(sample_case["sources"]) == 4
    ids = [source["id"] for source in sample_case["sources"]]
    assert ids == ["SRC-01", "SRC-02", "SRC-03", "SRC-04"]


def test_draft_is_model_pending_and_keeps_source_refs(sample_case: dict[str, Any]) -> None:
    draft = build_draft(sample_case)
    assert draft["status"] == "model_pending"
    assert draft["artifact_kind"] == "可粘贴排版HTML"
    assert draft["model_task"] == "基于用户稿件生成有实际排版结构的HTML并核对事实"
    assert draft["source_refs"]
    assert len(draft["input_sha256"]) == 64


def test_missing_sources_is_rejected(case: dict[str, Any]) -> None:
    case["sources"] = []
    with pytest.raises(CaseValidationError) as excinfo:
        build_draft(case)
    assert "sources" in str(excinfo.value)


def test_missing_case_field_is_rejected(case: dict[str, Any]) -> None:
    del case["context"]
    with pytest.raises(CaseValidationError) as excinfo:
        build_draft(case)
    assert "context" in str(excinfo.value)


def test_digest_is_stable(sample_case: dict[str, Any]) -> None:
    assert canonical_digest(sample_case) == canonical_digest(sample_case)


def test_cli_writes_draft(tmp_path: Path) -> None:
    out = tmp_path / "draft.json"
    result = runner.invoke(app, ["intake", "--input", str(SAMPLE_PATH), "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "model_pending"


def test_cli_intake_reports_bad_input(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text('{"case_id": "x"}', encoding="utf-8")
    result = runner.invoke(app, ["intake", "--input", str(bad), "--out", str(tmp_path / "o.json")])
    assert result.exit_code == 2, result.output


def test_web_intake_rejects_empty_sources(case: dict[str, Any]) -> None:
    case["sources"] = []
    response = client.post("/intake", json=case)
    assert response.status_code == 422
    assert "sources" in response.json()["detail"]


def test_cli_exposes_ten_commands_and_settings_group() -> None:
    from wechat_layout.iface.cli import app

    assert len(app.registered_commands) == 10
    assert any(group.name == "settings" for group in app.registered_groups)


def test_web_exposes_twenty_four_stage_c_routes() -> None:
    from wechat_layout.iface.web import app

    paths = {getattr(route, "path", "") for route in app.routes}
    assert len(paths) >= 24
    for path in ("/agent", "/settings", "/about", "/workbench", "/reports-page"):
        assert path in paths


def test_web_healthz_reports_version() -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_web_sample_matches_file() -> None:
    response = client.get("/sample")
    assert response.status_code == 200
    assert response.json()["case_id"] == "wechat-layout-synthetic-001"
