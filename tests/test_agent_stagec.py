"""Stage C: tool loop, plan replay, agent HTTP and BYOK."""
from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient

from tests.fixture_model import build_output
from wechat_layout.domain import agent, ai_settings
from wechat_layout.domain.plan import PlanError
from wechat_layout.domain.store import SheetStore
from wechat_layout.domain.tools import ToolArgumentError, ToolNotFoundError, ToolRegistry
from wechat_layout.iface import web


def _decide(facts):
    output = build_output(facts)

    def decide(state, trace):
        if state["step"] == 1:
            return {
                "action": "tool",
                "tool": "layout_overview",
                "args": {},
                "reason": "先看总览与计数。",
            }
        if state["step"] == 2:
            return {
                "action": "tool",
                "tool": "block_detail",
                "args": {"block_id": facts["blocks"][0]["block_id"]},
                "reason": "核对首块原文。",
            }
        return {"action": "final", "output": copy.deepcopy(output), "reason": "证据足够。"}

    return decide


def test_seven_tools_and_argument_errors(facts, case):
    registry = ToolRegistry(facts, case["sources"])
    names = [item["name"] for item in registry.describe()]
    assert len(names) == 7
    assert "layout_overview" in names and "claim_detail" in names
    with pytest.raises(ToolNotFoundError):
        registry.call("nope", {})
    with pytest.raises(ToolArgumentError):
        registry.call("block_detail", {})
    with pytest.raises(ToolArgumentError):
        registry.call("layout_overview", {"x": 1})


def test_agent_run_and_confirm_replay(facts, case, tmp_path):
    store = SheetStore(tmp_path / "agent.db")
    record = agent.run_agent_report(case, decide=_decide(facts), store=store)
    assert record["marks"]["passed"] is True
    assert record["agent_plan"]["summary"]["tool_calls"] == 2
    assert record["plan_sha256"] and record["final_sha256"]
    confirmed = agent.confirm_agent(record["report_id"], store=store)
    assert confirmed["status"] == "confirmed"


def test_confirm_rejects_tampered_observation(facts, case, tmp_path):
    store = SheetStore(tmp_path / "tamper.db")
    record = agent.run_agent_report(case, decide=_decide(facts), store=store)
    row = store.get(record["report_id"])
    row["facts"]["blocks"][0]["text"] = "被改过的原文"
    store.save(row)
    with pytest.raises(agent.TamperError):
        agent.confirm_agent(record["report_id"], store=store)


def test_plan_requires_two_tools(facts, case, tmp_path):
    def decide(state, trace):
        return {"action": "final", "output": build_output(facts), "reason": "跳过工具。"}

    with pytest.raises(PlanError):
        agent.run_agent_report(case, decide=decide, store=SheetStore(tmp_path / "x.db"))


def test_settings_api_masks_key(tmp_path, monkeypatch):
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(tmp_path / "settings.db"))
    saved = ai_settings.save_settings("https://api.example.com/v1", "demo", "sk-abcdef")
    assert saved["has_key"] is True
    view = ai_settings.settings_view()
    assert view["key_masked"].endswith("cdef")
    assert "abcdef" not in json.dumps(view)


def test_agent_http_and_pages(facts, case, tmp_path, monkeypatch):
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(tmp_path / "web.db"))
    client = TestClient(web.app)
    assert client.get("/agent").status_code == 200
    assert client.get("/settings").status_code == 200
    assert client.get("/about").status_code == 200
    assert client.get("/workbench").status_code == 200
    store = SheetStore(tmp_path / "web.db")
    record = agent.run_agent_report(case, decide=_decide(facts), store=store)
    store.close()
    detail = client.get(f"/reports/{record['report_id']}")
    assert detail.status_code == 200
    assert detail.json()["counts"]["blocks"] >= 6


def test_agent_endpoint_maps_plan_error(facts, monkeypatch):
    def boom(*args, **kwargs):
        raise PlanError("模型未按协议")

    monkeypatch.setattr(agent, "run_agent_report", boom)
    client = TestClient(web.app)
    response = client.post("/agent/reports", json={})
    assert response.status_code in {422, 502}
