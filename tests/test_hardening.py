"""Hardening tests for provenance, edits, plans and per-call model settings."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from tests.fixture_model import StubModel, build_output
from wechat_layout.domain import ai_settings, engine
from wechat_layout.domain.agent import run_agent_report
from wechat_layout.domain.engine import (
    ConfirmedVersionError,
    EditsRejected,
    TamperError,
    apply_edits,
    assemble,
    confirm_report,
    run_report,
)
from wechat_layout.domain.facts import build_facts
from wechat_layout.domain.gate import check_output
from wechat_layout.domain.model import ModelConfig
from wechat_layout.domain.store import SheetStore
from wechat_layout.iface import web
from wechat_layout.iface.cli import app as cli_app

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "examples" / "wechat-layout-case.json"
runner = CliRunner()


def _config(stub: StubModel) -> ModelConfig:
    return ModelConfig(
        base_url=stub.base_url, api_key="synthetic-key", model="synthetic-model", timeout=10
    )


def _edited_summary(facts: dict[str, Any]) -> str:
    return build_output(facts)["summary"] + " 复核后保留原结构。"


def _agent_queue(facts: dict[str, Any]) -> list[str]:
    output = build_output(facts)
    output["summary"] = _edited_summary(facts)
    claim = facts["claims"][0]["claim_id"]
    source = facts["sources"][0]["id"]
    decisions = [
        {
            "action": "tool",
            "tool": "block_detail",
            "args": {"block_id": "NOPE"},
            "reason": "先试读未知块。",
        },
        {"action": "tool", "tool": "layout_overview", "args": {}, "reason": "总览结构。"},
        {
            "action": "tool",
            "tool": "claim_detail",
            "args": {"claim_id": claim},
            "reason": "核对数字表述。",
        },
        {
            "action": "tool",
            "tool": "source_lookup",
            "args": {"source_id": source},
            "reason": "核对来源原文。",
        },
        {"action": "final", "output": output, "reason": "证据足够，出终稿。"},
    ]
    return [json.dumps(item, ensure_ascii=False) for item in decisions]


def test_stored_case_draft_and_facts_are_complete(
    case: dict[str, Any], facts: dict[str, Any], store: SheetStore
) -> None:
    with StubModel(build_output(facts)) as stub:
        record, gate = run_report(case, config=_config(stub), store=store)
    row = store.get(record["report_id"])
    assert gate["passed"] is True
    assert row is not None
    assert row["case"] == case
    assert row["draft"] == engine.build_draft(case)
    assert row["facts"] == build_facts(case)
    assert row["stage"] == "base"
    assert row["plan"] is None
    assert row["digests"]["html_sha256"] == row["proof"]
    assert row["digests"]["markdown_sha256"]
    assert row["model_meta"]["source"] == "explicit"


def test_changed_payload_without_new_edit_log_is_rejected(
    case: dict[str, Any], facts: dict[str, Any], store: SheetStore
) -> None:
    with StubModel(build_output(facts)) as stub:
        record, _ = run_report(case, config=_config(stub), store=store)
    row = copy.deepcopy(record)
    row["payload"]["summary"] += " 偷改。"
    store.save(row)
    with pytest.raises(TamperError):
        confirm_report(record["report_id"], store=store)


def test_changed_case_is_rejected(
    case: dict[str, Any], facts: dict[str, Any], store: SheetStore
) -> None:
    with StubModel(build_output(facts)) as stub:
        record, _ = run_report(case, config=_config(stub), store=store)
    row = copy.deepcopy(record)
    row["case"]["sources"][0]["name"] = "被篡改来源"
    store.save(row)
    with pytest.raises(TamperError):
        confirm_report(record["report_id"], store=store)


def test_agent_plan_binds_tools_output_and_recovery(
    case: dict[str, Any], facts: dict[str, Any], store: SheetStore
) -> None:
    with StubModel("unused") as stub:
        stub.queue.extend(_agent_queue(facts))
        record = run_agent_report(case, config=_config(stub), store=store)
    assert record["stage"] == "agent"
    assert record["plan"]["summary"]["step_count"] == 5
    assert record["plan"]["summary"]["tool_calls"] == 3
    assert record["plan"]["trace"][0]["error"].startswith("ToolArgumentError")
    assert record["marks"]["agent_plan"] == record["plan"]
    assert record["plan_sha256"] == record["digests"]["plan_sha256"]
    assert record["final_sha256"] == record["digests"]["final_sha256"]


def test_agent_final_tamper_is_rejected(
    case: dict[str, Any], facts: dict[str, Any], store: SheetStore
) -> None:
    with StubModel("unused") as stub:
        stub.queue.extend(_agent_queue(facts))
        record = run_agent_report(case, config=_config(stub), store=store)
    row = copy.deepcopy(record)
    row["model_output"]["summary"] += " 偷改。"
    store.save(row)
    with pytest.raises(TamperError):
        confirm_report(record["report_id"], store=store)


def test_agent_missing_plan_is_rejected(
    case: dict[str, Any], facts: dict[str, Any], store: SheetStore
) -> None:
    with StubModel("unused") as stub:
        stub.queue.extend(_agent_queue(facts))
        record = run_agent_report(case, config=_config(stub), store=store)
    row = copy.deepcopy(record)
    row["plan"] = None
    store.save(row)
    with pytest.raises(TamperError):
        confirm_report(record["report_id"], store=store)


def test_base_plan_is_rejected(
    case: dict[str, Any], facts: dict[str, Any], store: SheetStore
) -> None:
    with StubModel(build_output(facts)) as stub:
        record, _ = run_report(case, config=_config(stub), store=store)
    row = copy.deepcopy(record)
    row["plan"] = {"unexpected": True}
    store.save(row)
    with pytest.raises(TamperError):
        confirm_report(record["report_id"], store=store)


def test_legal_edit_keeps_original_plan_and_source(
    case: dict[str, Any], facts: dict[str, Any], store: SheetStore
) -> None:
    with StubModel("unused") as stub:
        stub.queue.extend(_agent_queue(facts))
        record = run_agent_report(case, config=_config(stub), store=store)
    edited = apply_edits(
        record["report_id"],
        {"summary": record["payload"]["summary"] + " 编辑后保留。"},
        store=store,
    )
    assert edited["version"] == 2
    assert edited["stage"] == "agent"
    assert edited["plan"] == record["plan"]
    assert edited["original_output"] == record["original_output"]
    assert edited["model_output"] == record["model_output"]
    assert edited["edited"] is True
    assert len(edited["edit_log"]) == 1
    assert edited["edit_log"][0]["fields"] == ["summary"]
    assert edited["edit_log"][0]["before_sha256"] != edited["edit_log"][0]["after_sha256"]
    confirmed = confirm_report(edited["report_id"], store=store)
    assert confirmed["status"] == "confirmed"
    assert confirmed["render_status"] == "edited"


def test_confirmed_record_rejects_edits(
    case: dict[str, Any], facts: dict[str, Any], store: SheetStore
) -> None:
    with StubModel(build_output(facts)) as stub:
        record, _ = run_report(case, config=_config(stub), store=store)
    confirm_report(record["report_id"], store=store)
    with pytest.raises(ConfirmedVersionError):
        apply_edits(record["report_id"], {"summary": "改不了。"}, store=store)


def test_unknown_edit_key_is_rejected(
    case: dict[str, Any], facts: dict[str, Any], store: SheetStore
) -> None:
    with StubModel(build_output(facts)) as stub:
        record, _ = run_report(case, config=_config(stub), store=store)
    with pytest.raises(EditsRejected):
        apply_edits(record["report_id"], {"unknown": 1}, store=store)


def test_edit_log_replays_before_and_after(
    case: dict[str, Any], facts: dict[str, Any], store: SheetStore
) -> None:
    with StubModel(build_output(facts)) as stub:
        record, _ = run_report(case, config=_config(stub), store=store)
    edited = apply_edits(record["report_id"], {"summary": _edited_summary(facts)}, store=store)
    assert edited["edit_log"][0]["after"] == {"summary": edited["payload"]["summary"]}
    confirmed = confirm_report(edited["report_id"], store=store)
    assert confirmed["status"] == "confirmed"


def test_edit_log_detects_model_output_change(
    case: dict[str, Any], facts: dict[str, Any], store: SheetStore
) -> None:
    with StubModel(build_output(facts)) as stub:
        record, _ = run_report(case, config=_config(stub), store=store)
    edited = apply_edits(record["report_id"], {"summary": _edited_summary(facts)}, store=store)
    row = copy.deepcopy(edited)
    row["model_output"]["summary"] += " 偷改模型稿。"
    store.save(row)
    with pytest.raises(TamperError):
        confirm_report(edited["report_id"], store=store)


def test_web_confirm_uses_complete_validation(
    case: dict[str, Any],
    facts: dict[str, Any],
    model_env: StubModel,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = tmp_path / "web-hardening.db"
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(db))
    client = TestClient(web.app)
    response = client.post("/reports", json=case)
    assert response.status_code == 200, response.text
    report_id = response.json()["report_id"]
    store = SheetStore(db)
    row = store.get(report_id)
    assert row is not None
    row["payload"]["summary"] += " 偷改。"
    store.save(row)
    store.close()
    confirm = client.post(f"/reports/{report_id}/confirm")
    assert confirm.status_code == 409
    assert "tamper" in confirm.text.lower() or "gate" in confirm.text.lower()


def test_cli_confirm_uses_complete_validation(
    case: dict[str, Any], facts: dict[str, Any], model_env: StubModel, tmp_path: Path
) -> None:
    db = tmp_path / "cli.db"
    run = runner.invoke(cli_app, ["run", "--input", str(SAMPLE_PATH), "--db", str(db)])
    assert run.exit_code == 0, run.output
    store = SheetStore(db)
    rows = store.list()
    assert len(rows) == 1
    row = rows[0]
    row["payload"]["summary"] += " 偷改。"
    store.save(row)
    store.close()
    confirm = runner.invoke(cli_app, ["confirm", "--report-id", row["report_id"], "--db", str(db)])
    assert confirm.exit_code == 8, confirm.output


def test_effective_config_uses_saved_settings_per_call(
    case: dict[str, Any],
    facts: dict[str, Any],
    model_env: StubModel,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(tmp_path / "settings.db"))
    monkeypatch.setenv("WECHAT_LAYOUT_MODEL_BASE_URL", "")
    monkeypatch.setenv("WECHAT_LAYOUT_MODEL_API_KEY", "")
    monkeypatch.setenv("WECHAT_LAYOUT_MODEL_NAME", "")
    ai_settings.save_settings(model_env.base_url, "saved-model", "saved-key", "10")
    store = SheetStore(tmp_path / "sheets.db")
    try:
        record, gate = run_report(case, store=store)
    finally:
        store.close()
    assert gate["passed"] is True
    assert record["model_meta"]["source"] == "effective_config"
    assert record["model_meta"]["model"] == "saved-model"
    assert model_env.exchanges[-1]["authorization"] == "Bearer saved-key"


def test_agent_uses_saved_settings_per_call(
    case: dict[str, Any],
    facts: dict[str, Any],
    model_env: StubModel,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(tmp_path / "agent-settings.db"))
    for name in (
        "WECHAT_LAYOUT_MODEL_BASE_URL",
        "WECHAT_LAYOUT_MODEL_API_KEY",
        "WECHAT_LAYOUT_MODEL_NAME",
    ):
        monkeypatch.setenv(name, "")
    ai_settings.save_settings(model_env.base_url, "saved-agent", "saved-agent-key", "10")
    model_env.queue.extend(_agent_queue(facts))
    store = SheetStore(tmp_path / "agent-sheets.db")
    try:
        record = run_agent_report(case, store=store)
    finally:
        store.close()
    assert record["stage"] == "agent"
    assert record["model_meta"]["model"] == "saved-agent"
    assert all(item["authorization"] == "Bearer saved-agent-key" for item in model_env.exchanges)


def test_empty_key_sends_no_bearer(
    case: dict[str, Any],
    facts: dict[str, Any],
    model_env: StubModel,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(tmp_path / "empty-key.db"))
    for name in (
        "WECHAT_LAYOUT_MODEL_BASE_URL",
        "WECHAT_LAYOUT_MODEL_API_KEY",
        "WECHAT_LAYOUT_MODEL_NAME",
    ):
        monkeypatch.setenv(name, "")
    ai_settings.save_settings(model_env.base_url, "empty-key-model", "", "10")
    store = SheetStore(tmp_path / "empty-sheets.db")
    try:
        record, gate = run_report(case, store=store)
    finally:
        store.close()
    assert gate["passed"] is True
    assert record["model_meta"]["api_key_present"] is False
    assert model_env.exchanges[-1]["authorization"] == ""


def test_field_priority_and_provenance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(tmp_path / "priority.db"))
    for name in (
        "LLM_BASE_URL",
        "LLM_MODEL",
        "LLM_API_KEY",
        "LLM_TIMEOUT_SECONDS",
        "WECHAT_LAYOUT_MODEL_BASE_URL",
        "WECHAT_LAYOUT_MODEL_API_KEY",
        "WECHAT_LAYOUT_MODEL_NAME",
        "WECHAT_LAYOUT_MODEL_TIMEOUT",
    ):
        monkeypatch.setenv(name, "")
    ai_settings.save_settings("https://saved.example/v1", "saved-model", "saved-key", "12")
    monkeypatch.setenv("LLM_BASE_URL", "https://env.example/v1")
    monkeypatch.setenv("LLM_MODEL", "env-model")
    monkeypatch.setenv("LLM_API_KEY", "env-key")
    view = ai_settings.view()
    assert view["fields"]["sources"] == {
        "base_url": "environment",
        "model": "environment",
        "api_key": "environment",
        "timeout": "database",
    }
    assert view["base_url"] == "https://env.example/v1"
    assert view["model"] == "env-model"
    assert view["has_key"] is True


def test_clear_key_keeps_external_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(tmp_path / "clear.db"))
    for name in (
        "LLM_BASE_URL",
        "LLM_MODEL",
        "LLM_API_KEY",
        "LLM_TIMEOUT_SECONDS",
        "WECHAT_LAYOUT_MODEL_BASE_URL",
        "WECHAT_LAYOUT_MODEL_API_KEY",
        "WECHAT_LAYOUT_MODEL_NAME",
        "WECHAT_LAYOUT_MODEL_TIMEOUT",
    ):
        monkeypatch.setenv(name, "")
    ai_settings.save_settings("https://saved.example/v1", "saved-model", "saved-key")
    monkeypatch.setenv("LLM_API_KEY", "external-key")
    view = ai_settings.clear_key()
    assert view["has_key"] is True
    assert view["source"] == "environment"
    monkeypatch.setenv("LLM_API_KEY", "")
    cleared = ai_settings.clear_key()
    assert cleared["has_key"] is False


def test_assembled_stage_and_digest_are_stable(case: dict[str, Any], facts: dict[str, Any]) -> None:
    output = build_output(facts)
    gate = check_output(output, facts)
    base = assemble(case, facts, output, gate)
    agent = assemble(case, facts, output, gate, plan=_minimal_plan(facts, output))
    assert base["report_id"] != agent["report_id"]
    assert base["digests"]["final_sha256"] != agent["digests"]["final_sha256"]
    assert base["render_status"] == "model_validated"
    assert base["proof"] == base["digests"]["html_sha256"]


def _minimal_plan(facts: dict[str, Any], output: dict[str, Any]) -> dict[str, Any]:
    from wechat_layout.domain import tools
    from wechat_layout.domain.plan import explain_trace, plan_summary

    trace = [
        {
            "step": 1,
            "tool": "layout_overview",
            "args": {},
            "reason": "总览。",
            "observation": tools.ToolRegistry(facts, []).call("layout_overview", {})["observation"],
            "observation_sha256": "",
            "error": "",
            "output": None,
        },
        {
            "step": 2,
            "tool": "style_detail",
            "args": {},
            "reason": "样式。",
            "observation": tools.ToolRegistry(facts, []).call("style_detail", {})["observation"],
            "observation_sha256": "",
            "error": "",
            "output": None,
        },
        {
            "step": 3,
            "tool": None,
            "args": {},
            "reason": "终稿。",
            "observation": None,
            "observation_sha256": "",
            "error": "",
            "output": output,
        },
    ]
    for step in trace[:2]:
        step["observation_sha256"] = tools.ToolRegistry(facts, []).call(step["tool"], {})[
            "observation_sha256"
        ]
    return {
        "tool_version": tools.TOOL_VERSION,
        "step_limit": tools.TOOL_STEP_LIMIT,
        "trace": trace,
        "summary": plan_summary(trace),
        "explain": explain_trace(trace),
        "http_requests": 0,
    }
