"""Build the actual test-evidence bundle for wechat-layout."""

from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from tests.fixture_model import StubModel, build_output
from wechat_layout.domain import ai_settings
from wechat_layout.domain.agent import run_agent_report
from wechat_layout.domain.engine import apply_edits, confirm_report, run_report
from wechat_layout.domain.facts import build_facts
from wechat_layout.domain.model import ModelConfig
from wechat_layout.domain.store import SheetStore


def _json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def _config(stub: StubModel) -> ModelConfig:
    return ModelConfig(
        base_url=stub.base_url,
        api_key="synthetic-key",
        model="synthetic-model",
        timeout=10,
    )


def _agent_queue(facts: dict[str, Any], output: dict[str, Any]) -> list[str]:
    decisions = [
        {
            "action": "tool",
            "tool": "block_detail",
            "args": {"block_id": "NOPE"},
            "reason": "先试读不存在的块，验证失败恢复。",
        },
        {
            "action": "tool",
            "tool": "layout_overview",
            "args": {},
            "reason": "读取结构、数字表述与敏感词总量。",
        },
        {
            "action": "tool",
            "tool": "claim_detail",
            "args": {"claim_id": facts["claims"][0]["claim_id"]},
            "reason": "核对第一条数字表述。",
        },
        {
            "action": "tool",
            "tool": "source_lookup",
            "args": {"source_id": facts["sources"][0]["id"]},
            "reason": "核对来源原文与版本。",
        },
        {"action": "final", "output": output, "reason": "证据足够，出终稿。"},
    ]
    return [json.dumps(item, ensure_ascii=False) for item in decisions]


def _live_byok(
    case: dict[str, Any],
    facts: dict[str, Any],
    output: dict[str, Any],
    tmp_path: Path,
    monkeypatch: Any,
) -> dict[str, bool]:
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(tmp_path / "byok-settings.db"))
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
    store = SheetStore(tmp_path / "byok-sheets.db")
    observations: dict[str, bool] = {}
    try:
        with StubModel(output) as stub:
            ai_settings.save_settings(stub.base_url, "byok-a", "key-a", "10")
            run_report(case, store=store)
            observations["saved_a"] = stub.exchanges[-1]["authorization"] == "Bearer key-a"

            ai_settings.save_settings(stub.base_url, "byok-b", "key-b", "10")
            run_report(case, store=store)
            observations["saved_b"] = stub.exchanges[-1]["authorization"] == "Bearer key-b"

            ai_settings.clear_key()
            run_report(case, store=store)
            observations["clear_no_bearer"] = stub.exchanges[-1]["authorization"] == ""

            monkeypatch.setenv("LLM_BASE_URL", stub.base_url)
            monkeypatch.setenv("LLM_MODEL", "external-model")
            monkeypatch.setenv("LLM_API_KEY", "external-key")
            record, _ = run_report(case, store=store)
            observations["environment_override"] = (
                record["model_meta"]["model"] == "external-model"
                and stub.exchanges[-1]["authorization"] == "Bearer external-key"
            )
            observations["clear_kept_external"] = ai_settings.clear_key()["has_key"] is True

            monkeypatch.setenv("LLM_API_KEY", "")
            observations["clear_removed_saved"] = ai_settings.clear_key()["has_key"] is False
    finally:
        store.close()
    return observations


def test_evidence_bundle(tmp_path: Path, monkeypatch: Any) -> None:
    root = Path(os.environ.get("WECHAT_LAYOUT_TEST_EVIDENCE", str(tmp_path / "test-evidence")))
    root.mkdir(parents=True, exist_ok=True)
    case = json.loads(
        (Path(__file__).resolve().parents[1] / "examples" / "wechat-layout-case.json").read_text(
            "utf-8"
        )
    )
    facts = build_facts(copy.deepcopy(case))
    base_a = build_output(facts)
    base_b = copy.deepcopy(base_a)
    base_b["summary"] += " 复核后保留原结构。"
    agent_output = copy.deepcopy(base_a)
    agent_output["summary"] += " Agent 复核后保留原结构。"

    _json(root / "case.json", case)
    store = SheetStore(tmp_path / "evidence.db")
    try:
        with StubModel(base_a) as stub:
            base_a_record, _ = run_report(case, config=_config(stub), store=store)
        base_a_confirm = confirm_report(base_a_record["report_id"], store=store)
        _json(root / "base-a-review.json", base_a_record)
        _text(root / "base-a-review.md", base_a_record["markdown"])
        _text(root / "base-a-review.html", base_a_record["html"])
        _json(root / "base-a-confirm.json", base_a_confirm)
        _text(root / "base-a-confirm.md", base_a_confirm["markdown"])
        _text(root / "base-a-confirm.html", base_a_confirm["html"])

        with StubModel(base_b) as stub:
            base_b_record, _ = run_report(case, config=_config(stub), store=store)
        _json(root / "base-b-review.json", base_b_record)
        _text(root / "base-b-review.md", base_b_record["markdown"])
        edited = apply_edits(
            base_b_record["report_id"],
            {"summary": base_b_record["payload"]["summary"] + " 发布前已复核。"},
            store=store,
        )
        _json(root / "edit-before.json", base_b_record)
        _json(root / "edit-after.json", edited)
        _json(root / "edit-log.json", edited["edit_log"])
        confirmed_edit = confirm_report(edited["report_id"], store=store)
        _json(root / "confirm-review.json", confirmed_edit)
        _text(root / "confirm-review.md", confirmed_edit["markdown"])
        _text(root / "confirm-review.html", confirmed_edit["html"])

        with StubModel("unused") as stub:
            stub.queue.extend(_agent_queue(facts, agent_output))
            config = ModelConfig(
                base_url=stub.base_url,
                api_key="synthetic-key",
                model="synthetic-agent",
                timeout=10,
            )
            agent_record = run_agent_report(case, config=config, store=store)
            exchanges = copy.deepcopy(stub.exchanges)
        agent_confirm = confirm_report(agent_record["report_id"], store=store)
        _json(root / "agent-http-exchanges.json", exchanges)
        _json(root / "agent-plan.json", agent_record["plan"])
        _json(root / "agent-review.json", agent_record)
        _text(root / "agent-review.md", agent_record["markdown"])
        _text(root / "agent-review.html", agent_record["html"])
        _json(root / "agent-confirm.json", agent_confirm)
        _json(
            root / "failure-recovery.json",
            {
                "failed_step": agent_record["plan"]["trace"][0],
                "continued_step": agent_record["plan"]["trace"][1],
                "summary": agent_record["plan"]["summary"],
            },
        )
    finally:
        store.close()

    live = _live_byok(case, facts, base_a, tmp_path, monkeypatch)
    _json(root / "live-byok.json", live)
    assert all(live.values()), live

    core = sorted(
        path
        for path in root.rglob("*")
        if path.is_file()
        and path.name not in {"manifest.json", "manifest-verification.json", "tamper.json"}
        and not path.name.endswith(".tampered.json")
    )
    files = []
    for path in core:
        data = path.read_bytes()
        files.append(
            {
                "path": path.relative_to(root).as_posix(),
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
            }
        )
    manifest = {"root": root.name, "files": files, "count": len(files)}
    _json(root / "manifest.json", manifest)

    mismatches = []
    for item in manifest["files"]:
        data = (root / item["path"]).read_bytes()
        if len(data) != item["bytes"] or hashlib.sha256(data).hexdigest() != item["sha256"]:
            mismatches.append(item["path"])
    _json(
        root / "manifest-verification.json",
        {"all_ok": not mismatches, "mismatches": mismatches, "count": len(files)},
    )
    assert mismatches == []

    target = root / "agent-plan.json"
    original = target.read_bytes()
    expected = hashlib.sha256(original).hexdigest()
    tampered = bytearray(original)
    tampered[len(tampered) // 2] ^= 1
    tampered_path = root / "agent-plan.tampered.json"
    tampered_path.write_bytes(bytes(tampered))
    actual = hashlib.sha256(tampered_path.read_bytes()).hexdigest()
    _json(
        root / "tamper.json",
        {
            "file": "agent-plan.json",
            "expected_sha256": expected,
            "tampered_sha256": actual,
            "detected": expected != actual,
            "mismatches": 1 if expected != actual else 0,
        },
    )
    assert expected != actual
