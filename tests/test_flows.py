"""End-to-end flows: model call, gates, storage, edit, confirm and both interfaces."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from tests.fixture_model import StubModel, build_output
from wechat_layout.domain.engine import (
    ConfirmedVersionError,
    EditsRejected,
    GateFailure,
    ReportNotFound,
    TamperError,
    apply_edits,
    confirm_report,
    run_report,
)
from wechat_layout.domain.model import ModelConfig, ModelConfigError
from wechat_layout.domain.store import SheetStore
from wechat_layout.iface.cli import app as cli_app
from wechat_layout.iface.web import app as web_app

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "examples" / "wechat-layout-case.json"
runner = CliRunner()


def _config(model: StubModel) -> ModelConfig:
    return ModelConfig(base_url=model.base_url, api_key="synthetic-key", model="synthetic-model")


def _store(tmp_path: Path) -> SheetStore:
    return SheetStore(tmp_path / "sheets.db")


def test_run_report_stores_validated_sheet(tmp_path: Path, case: dict[str, Any]) -> None:
    store = _store(tmp_path)
    try:
        with StubModel(build_output_fixture(case)) as model:
            record, gate = run_report(case, config=_config(model), store=store)
        assert gate["passed"] is True
        assert record["status"] == "model_validated"
        assert record["report_id"].startswith("WL-")
        assert len(record["report_id"]) == 15
        assert record["html"].startswith("<div style=")
        assert "<section" in record["html"]
        assert record["section_count"] == 7
        assert record["claim_count"] == 8
        assert len(record["html"].encode("utf-8")) == record["html_bytes"]
        assert record["proof"] == hashlib.sha256(record["html"].encode("utf-8")).hexdigest()
        stored = store.get(record["report_id"])
        assert stored is not None
        assert stored["payload"]["layout"][0]["kind"] == "lead"
    finally:
        store.close()


def build_output_fixture(case: dict[str, Any]) -> dict[str, Any]:
    from wechat_layout.domain.facts import build_facts

    return build_output(build_facts(copy.deepcopy(case)))


def test_gate_failure_is_stored_and_raised(tmp_path: Path, case: dict[str, Any]) -> None:
    store = _store(tmp_path)
    broken = build_output_fixture(case)
    broken["title"]["text"] = "行业第一的动线重排与履约提速实验记录"
    try:
        with StubModel(broken) as model:
            with pytest.raises(GateFailure) as excinfo:
                run_report(case, config=_config(model), store=store)
        rows = store.list()
        assert len(rows) == 1
        assert rows[0]["status"] == "gate_failed"
        assert "G3-4" in excinfo.value.gate["failed"]
    finally:
        store.close()


def test_missing_model_config_fails_before_calling_model(
    tmp_path: Path, case: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(tmp_path / "empty-settings.db"))
    for key in (
        "WECHAT_LAYOUT_MODEL_BASE_URL",
        "WECHAT_LAYOUT_MODEL_API_KEY",
        "WECHAT_LAYOUT_MODEL_NAME",
    ):
        monkeypatch.delenv(key, raising=False)
    store = _store(tmp_path)
    try:
        with pytest.raises(ModelConfigError):
            run_report(case, store=store)
    finally:
        store.close()


def test_edit_creates_new_version_and_rechecks(tmp_path: Path, case: dict[str, Any]) -> None:
    store = _store(tmp_path)
    try:
        with StubModel(build_output_fixture(case)) as model:
            record, _ = run_report(case, config=_config(model), store=store)
        edited = apply_edits(
            record["report_id"],
            {"digest": {"text": "三仓把复核位从 2 个加到 5 个，履约压到 12 小时。",
                        "reason": "摘要压得更短，只保留复核位与履约两个信息点。"}},
            store=store,
        )
        assert edited["version"] == 2
        assert edited["status"] == "edited"
        assert edited["report_id"] != record["report_id"]
        assert edited["edits"][-1]["keys"] == ["digest"]
    finally:
        store.close()


def test_edit_rejects_unknown_keys(tmp_path: Path, case: dict[str, Any]) -> None:
    store = _store(tmp_path)
    try:
        with StubModel(build_output_fixture(case)) as model:
            record, _ = run_report(case, config=_config(model), store=store)
        with pytest.raises(EditsRejected):
            apply_edits(record["report_id"], {"unknown": 1}, store=store)
    finally:
        store.close()


def test_edit_that_breaks_gates_is_rejected(tmp_path: Path, case: dict[str, Any]) -> None:
    store = _store(tmp_path)
    try:
        with StubModel(build_output_fixture(case)) as model:
            record, _ = run_report(case, config=_config(model), store=store)
        with pytest.raises(EditsRejected):
            apply_edits(
                record["report_id"],
                {"title": {"text": "行业内第一的动线重排", "reason": "改标题测试门禁。"}},
                store=store,
            )
    finally:
        store.close()


def test_confirm_locks_and_blocks_edits(tmp_path: Path, case: dict[str, Any]) -> None:
    store = _store(tmp_path)
    try:
        with StubModel(build_output_fixture(case)) as model:
            record, _ = run_report(case, config=_config(model), store=store)
        confirmed = confirm_report(record["report_id"], store=store)
        assert confirmed["status"] == "confirmed"
        with pytest.raises(ConfirmedVersionError):
            apply_edits(record["report_id"], {"summary": "x"}, store=store)
    finally:
        store.close()


def test_tampered_html_is_detected(tmp_path: Path, case: dict[str, Any]) -> None:
    store = _store(tmp_path)
    try:
        with StubModel(build_output_fixture(case)) as model:
            record, _ = run_report(case, config=_config(model), store=store)
        tampered = {**record, "html": record["html"].replace("48 小时", "24 小时")}
        store.save(tampered)
        with pytest.raises(TamperError):
            confirm_report(record["report_id"], store=store)
    finally:
        store.close()


def test_unknown_report_raises(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        with pytest.raises(ReportNotFound):
            apply_edits("WL-NOPE", {"summary": "x"}, store=store)
    finally:
        store.close()


def test_sheet_has_eight_sections(tmp_path: Path, case: dict[str, Any]) -> None:
    store = _store(tmp_path)
    try:
        with StubModel(build_output_fixture(case)) as model:
            record, _ = run_report(case, config=_config(model), store=store)
        headings = [
            f"## {index}." for index in range(1, 9)
        ]
        for heading in headings:
            assert heading in record["markdown"]
        assert "| 编号 | 所在块 | 原文句子 | 数字 | 结论 | 引用来源 |" in record["markdown"]
    finally:
        store.close()


def test_cli_run_and_export(
    tmp_path: Path, case: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "cli.db"
    input_path = tmp_path / "case.json"
    input_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    with StubModel(build_output_fixture(case)) as model:
        monkeypatch.setenv("WECHAT_LAYOUT_MODEL_BASE_URL", model.base_url)
        monkeypatch.setenv("WECHAT_LAYOUT_MODEL_API_KEY", "synthetic-key")
        monkeypatch.setenv("WECHAT_LAYOUT_MODEL_NAME", "synthetic-model")
        result = runner.invoke(
            cli_app, ["run", "--input", str(input_path), "--db", str(db)]
        )
    assert result.exit_code == 0, result.output
    report_id = None
    store = SheetStore(db)
    try:
        rows = store.list()
        assert len(rows) == 1
        report_id = rows[0]["report_id"]
    finally:
        store.close()
    out = tmp_path / "paste.html"
    result = runner.invoke(
        cli_app,
        ["export", "--report-id", report_id, "--out", str(out), "--db", str(db)],
    )
    assert result.exit_code == 0, result.output
    assert out.read_text(encoding="utf-8").startswith("<div style=")


def test_cli_show_missing_report_exits_7(tmp_path: Path) -> None:
    result = runner.invoke(
        cli_app, ["show", "--report-id", "WL-NOPE", "--db", str(tmp_path / "x.db")]
    )
    assert result.exit_code == 7


def test_web_flow_with_stub_model(
    tmp_path: Path, case: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(tmp_path / "web.db"))
    client = TestClient(web_app)
    with StubModel(build_output_fixture(case)) as model:
        monkeypatch.setenv("WECHAT_LAYOUT_MODEL_BASE_URL", model.base_url)
        monkeypatch.setenv("WECHAT_LAYOUT_MODEL_API_KEY", "synthetic-key")
        monkeypatch.setenv("WECHAT_LAYOUT_MODEL_NAME", "synthetic-model")
        created = client.post("/reports", json=case)
        assert created.status_code == 200, created.text
        report_id = created.json()["report_id"]

    listing = client.get("/reports")
    assert listing.status_code == 200
    assert listing.json()["summary"]["sheets"] == 1

    detail = client.get(f"/reports/{report_id}")
    assert detail.status_code == 200
    assert detail.json()["counts"]["claims"] == 8

    page = client.get(f"/reports/{report_id}/page")
    assert page.status_code == 200
    assert "排版单" in page.text

    sheet = client.get(f"/reports/{report_id}/sheet")
    assert sheet.status_code == 200
    assert "## 3. 事实核对" in sheet.text

    html = client.get(f"/reports/{report_id}/html")
    assert html.status_code == 200
    assert html.text.startswith("<div style=")

    confirmed = client.post(f"/reports/{report_id}/confirm")
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "confirmed"

    missing = client.get("/reports/WL-NOPE")
    assert missing.status_code == 404


def test_web_reports_rejects_bad_case(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(tmp_path / "web2.db"))
    client = TestClient(web_app)
    response = client.post("/reports", json={"case_id": "x"})
    assert response.status_code in {422, 503}
