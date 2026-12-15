"""Agent orchestration for the WeChat layout sheet."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from wechat_layout.domain import tools
from wechat_layout.domain.engine import (
    GateFailure,
    _model_meta,
    assemble,
    confirm_report,
    run_report,
)
from wechat_layout.domain.engine import (
    TamperError as TamperError,
)
from wechat_layout.domain.facts import build_facts
from wechat_layout.domain.gate import check_output
from wechat_layout.domain.model import (
    HttpTransport,
    ModelConfig,
    ModelOutputError,
    parse_envelope,
    resolve_config,
)
from wechat_layout.domain.plan import (
    explain_trace,
    plan_summary,
    validate_plan,
)
from wechat_layout.domain.plan import (
    run_agent_plan as run_tool_plan,
)
from wechat_layout.domain.store import SheetStore


def run_agent_report(
    case: dict[str, Any],
    decide: Any = None,
    config: ModelConfig | None = None,
    transport: HttpTransport | None = None,
    store: SheetStore | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    facts = build_facts(case)
    store = store or SheetStore()
    source_refs = [
        {"name": item["name"].strip(), "version": item["version"].strip()}
        for item in case["sources"]
    ]
    effective_config = config
    if decide is None:
        if transport is None:
            effective_config = config or resolve_config()
            transport = HttpTransport(effective_config)

        def decide(state: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
            messages = build_agent_messages(state, trace, facts)
            envelope = transport.post(messages)
            return _parse_decision(parse_envelope(envelope))

    output, trace = run_tool_plan(decide, facts, source_refs)
    gate = check_output(output, facts)
    requests = int(getattr(transport, "requests_made", 0) or 0) if transport else 0
    plan = {
        "tool_version": tools.TOOL_VERSION,
        "step_limit": tools.TOOL_STEP_LIMIT,
        "trace": copy.deepcopy(trace),
        "summary": plan_summary(trace),
        "explain": explain_trace(trace),
        "http_requests": requests,
    }
    validate_plan(facts, source_refs, plan, output, output)
    model_meta = _model_meta(
        effective_config
        or (getattr(transport, "config", None) if transport is not None else None),
        requests=requests,
        source="callback"
        if decide is not None and transport is None
        else ("explicit" if effective_config is not None else "effective_config"),
    )
    record = assemble(
        case,
        facts,
        output,
        gate,
        status="model_validated" if gate["passed"] else "gate_failed",
        plan=plan,
        stage="agent",
        original_output=output,
        model_output=output,
        model_meta=model_meta,
        requests=requests,
    )
    record["requests"] = requests
    record["agent_plan"] = copy.deepcopy(plan)
    record["final_sha256"] = record["digests"]["final_sha256"]
    store.save(record)
    if not gate["passed"]:
        raise GateFailure(gate, record)
    _write_agent_evidence(record, trace, plan, requests)
    return record


def _parse_decision(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1])
    try:
        decision = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ModelOutputError("agent decision is not JSON") from exc
    if not isinstance(decision, dict):
        raise ModelOutputError("agent decision must be an object")
    return decision


def build_agent_messages(
    state: dict[str, Any], trace: list[dict[str, Any]], facts: dict[str, Any]
) -> list[dict[str, str]]:
    prompt = (
        "你是微信公众号排版编辑。程序已把稿件拆成 B 编号结构块、C 编号数字表述、"
        "敏感词与来源原文。请只输出一个 JSON 决策对象：\n"
        '- 需要证据时：{"action":"tool","tool":"工具名","args":{...},"reason":"..."}\n'
        '- 证据足够时：{"action":"final","output":{...完整排版对象...},"reason":"..."}\n'
        f"最多 {tools.TOOL_STEP_LIMIT} 步；至少使用两个不同工具；最终必须给完整 output。\n"
        "不得改写原文、自创数字、编造来源，不得输出解释文字。"
    )
    return [
        {"role": "system", "content": prompt},
        {
            "role": "user",
            "content": (
                "当前步骤："
                + str(state.get("step"))
                + "\n可用工具："
                + json.dumps(state.get("tools", []), ensure_ascii=False)
                + "\n已走轨迹："
                + json.dumps(trace, ensure_ascii=False)
                + "\n事实锚点："
                + json.dumps(
                    {
                        "case_id": facts["case_id"],
                        "counts": facts["counts"],
                        "anchors": facts["anchors"],
                        "block_ids": [row["block_id"] for row in facts["blocks"]],
                        "claim_ids": [row["claim_id"] for row in facts["claims"]],
                    },
                    ensure_ascii=False,
                )
            ),
        },
    ]


def _write_agent_evidence(
    record: dict[str, Any],
    trace: list[dict[str, Any]],
    plan: dict[str, Any],
    requests: int,
) -> Path | None:
    target = os.environ.get("WECHAT_LAYOUT_AGENT_EVIDENCE", "").strip()
    if not target:
        return None
    payload = {
        "synthetic": True,
        "review_id": record["report_id"],
        "report_id": record["report_id"],
        "stage": "agent",
        "http_requests": requests,
        "step_count": plan["summary"]["step_count"],
        "tool_calls": plan["summary"]["tool_calls"],
        "tools": plan["summary"]["tools"],
        "gate_passed": record["gate"]["passed"],
        "gate_checks": record["gate"]["checks_count"],
        "trace": copy.deepcopy(trace),
        "trace_sha256": hashlib.sha256(
            json.dumps(
                trace, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest(),
        "plan": copy.deepcopy(plan),
        "plan_sha256": record["digests"]["plan_sha256"],
        "final_sha256": record["digests"]["final_sha256"],
        "model_meta": copy.deepcopy(record["model_meta"]),
        "html_bytes": record["html_bytes"],
        "sheet_bytes": len(record["markdown"].encode("utf-8")),
    }
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def confirm_agent(report_id: str, store: SheetStore | None = None) -> dict[str, Any]:
    return confirm_report(report_id, store)


__all__ = [
    "build_agent_messages",
    "confirm_agent",
    "run_agent_report",
    "run_report",
]