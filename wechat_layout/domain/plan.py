"""Agent plan validation and replay for the WeChat layout sheet."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from wechat_layout.domain import spec, tools

STEP_LIMIT = tools.TOOL_STEP_LIMIT
PLAN_KEYS = {
    "tool_version",
    "step_limit",
    "trace",
    "summary",
    "explain",
    "http_requests",
}
STEP_KEYS = {
    "step",
    "tool",
    "args",
    "reason",
    "observation",
    "observation_sha256",
    "error",
    "output",
}


class PlanError(ValueError):
    """Raised when an agent plan is malformed or cannot be replayed."""


def _digest(payload: Any) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _step_record(
    step: int,
    *,
    tool: str | None = None,
    args: dict[str, Any] | None = None,
    reason: str = "",
    observation: dict[str, Any] | None = None,
    observation_sha256: str = "",
    error: str = "",
    output: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "step": step,
        "tool": tool,
        "args": args or {},
        "reason": reason,
        "observation": observation,
        "observation_sha256": observation_sha256,
        "error": error,
        "output": output,
    }


def validate_output(output: Any, facts: dict[str, Any]) -> dict[str, Any]:
    from wechat_layout.domain.gate import check_output

    if not isinstance(output, dict):
        raise PlanError("final output must be an object")
    missing = [key for key in spec.OUTPUT_KEYS if key not in output]
    if missing:
        raise PlanError(f"final output misses keys: {missing}")
    extra = [key for key in output if key not in spec.OUTPUT_KEYS]
    if extra:
        raise PlanError(f"final output has unexpected keys: {sorted(extra)}")
    for key in ("layout", "claims", "terms", "checks", "risks"):
        if not isinstance(output[key], list):
            raise PlanError(f"final output {key} must be an array")
    for key in ("summary",):
        if not isinstance(output[key], str):
            raise PlanError(f"final output {key} must be a string")
    for key in ("title", "digest"):
        if not isinstance(output[key], dict):
            raise PlanError(f"final output {key} must be an object")
    gate = check_output(output, facts)
    if not gate["passed"]:
        raise PlanError(f"final output fails gates: {gate['failed']}")
    return output


def _parse_decision(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1])
    try:
        decision = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PlanError("agent decision is not JSON") from exc
    if not isinstance(decision, dict):
        raise PlanError("agent decision must be an object")
    return decision


def run_agent_plan(
    decide: Any,
    facts: dict[str, Any],
    source_refs: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    registry = tools.ToolRegistry(facts, source_refs)
    trace: list[dict[str, Any]] = []
    state: dict[str, Any] = {"tools": registry.describe(), "trace": trace}
    while True:
        step = len(trace) + 1
        state["step"] = step
        decision = decide(state, trace)
        if not isinstance(decision, dict):
            raise PlanError("agent decision must be an object")
        action = decision.get("action")
        if action == "final":
            if step > STEP_LIMIT:
                raise PlanError(f"step limit {STEP_LIMIT} exceeded")
            output = validate_output(decision.get("output"), facts)
            reason = decision.get("reason", "")
            if not isinstance(reason, str):
                raise PlanError("final reason must be a string")
            trace.append(_step_record(step, reason=reason, output=output))
            return output, trace
        if action != "tool":
            raise PlanError(f"unknown agent action: {action!r}")
        if len(trace) >= STEP_LIMIT:
            raise PlanError(f"step limit {STEP_LIMIT} exceeded")
        name = decision.get("tool")
        args = decision.get("args", {})
        reason = decision.get("reason", "")
        if not isinstance(reason, str):
            raise PlanError("tool reason must be a string")
        try:
            result = registry.call(name, args)
            trace.append(
                _step_record(
                    step,
                    tool=name,
                    args=args,
                    reason=reason,
                    observation=result["observation"],
                    observation_sha256=result["observation_sha256"],
                )
            )
        except tools.ToolNotFoundError as exc:
            raise PlanError(str(exc)) from exc
        except tools.ToolError as exc:
            trace.append(
                _step_record(
                    step,
                    tool=name,
                    args=args if isinstance(args, dict) else {},
                    reason=reason,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )


def plan_summary(trace: list[dict[str, Any]]) -> dict[str, Any]:
    tool_steps = [step for step in trace if step["tool"] is not None]
    successful = [step for step in tool_steps if not step["error"]]
    outcomes = [
        {
            "step": step["step"],
            "tool": step["tool"],
            "ok": not bool(step["error"]),
            "error": step["error"],
            "observation_sha256": step["observation_sha256"],
        }
        for step in tool_steps
    ]
    return {
        "step_count": len(trace),
        "tool_calls": len(successful),
        "tools": sorted({step["tool"] for step in successful}),
        "failed_steps": len([step for step in tool_steps if step["error"]]),
        "outcomes": outcomes,
    }


def explain_trace(trace: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for step in trace:
        if step["tool"] is None:
            parts.append(f"第{step['step']}步出终稿")
            continue
        if step["error"]:
            parts.append(f"第{step['step']}步{step['tool']}失败并继续")
        else:
            parts.append(f"第{step['step']}步查{step['tool']}")
    return "；".join(parts) + "。"


def _typed_error(registry: tools.ToolRegistry, name: Any, args: Any) -> str:
    try:
        registry.call(name, args)
    except tools.ToolError as exc:
        return f"{type(exc).__name__}: {exc}"
    return ""


def validate_plan(
    facts: dict[str, Any],
    source_refs: list[dict[str, Any]],
    plan: dict[str, Any],
    original_output: dict[str, Any],
    model_output: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(plan, dict):
        raise PlanError("plan must be an object")
    if set(plan) != PLAN_KEYS:
        raise PlanError(f"plan keys mismatch: {sorted(set(plan) ^ PLAN_KEYS)}")
    if plan["tool_version"] != tools.TOOL_VERSION:
        raise PlanError("tool version mismatch")
    if plan["step_limit"] != STEP_LIMIT:
        raise PlanError("step limit mismatch")
    if not isinstance(plan["http_requests"], int) or plan["http_requests"] < 0:
        raise PlanError("http_requests must be a non-negative integer")
    trace = plan["trace"]
    if not isinstance(trace, list) or not trace:
        raise PlanError("plan trace must be a non-empty array")
    if len(trace) > STEP_LIMIT:
        raise PlanError("plan exceeds the step limit")
    if _digest(original_output) != _digest(model_output):
        raise PlanError("plan does not bind the original and model output")
    registry = tools.ToolRegistry(facts, source_refs)
    final_count = 0
    successful_tools: list[str] = []
    for expected_step, step in enumerate(trace, start=1):
        if not isinstance(step, dict) or set(step) != STEP_KEYS:
            raise PlanError(f"step {expected_step} has an invalid shape")
        if step["step"] != expected_step:
            raise PlanError(f"step numbering is not consecutive at {expected_step}")
        if not isinstance(step["reason"], str):
            raise PlanError(f"step {expected_step} reason is not a string")
        if not isinstance(step["args"], dict):
            raise PlanError(f"step {expected_step} args is not an object")
        if not isinstance(step["error"], str):
            raise PlanError(f"step {expected_step} error is not a string")
        if step["tool"] is None:
            if step["output"] is None or step["error"]:
                raise PlanError(f"final step {expected_step} is malformed")
            final_count += 1
        else:
            if step["output"] is not None:
                raise PlanError(f"tool step {expected_step} carries an output")
            if step["error"]:
                if step["observation"] is not None or step["observation_sha256"]:
                    raise PlanError(f"failed step {expected_step} carries an observation")
                expected = _typed_error(registry, step["tool"], step["args"])
                if step["error"] != expected:
                    raise PlanError(f"failed step {expected_step} does not replay")
            else:
                if not isinstance(step["observation"], dict):
                    raise PlanError(f"step {expected_step} observation is missing")
                if step["observation_sha256"] != _digest(step["observation"]):
                    raise PlanError(f"step {expected_step} observation digest mismatch")
                replayed = registry.call(step["tool"], step["args"])
                if replayed["observation"] != step["observation"]:
                    raise PlanError(f"step {expected_step} observation does not replay")
                if replayed["observation_sha256"] != step["observation_sha256"]:
                    raise PlanError(f"step {expected_step} observation sha does not replay")
                successful_tools.append(step["tool"])
    if final_count != 1:
        raise PlanError("plan must contain exactly one final step")
    if trace[-1]["tool"] is not None:
        raise PlanError("plan must end with a final step")
    if len(set(successful_tools)) < 2:
        raise PlanError("plan must use at least two distinct successful tools")
    final = trace[-1]["output"]
    if _digest(final) != _digest(original_output):
        raise PlanError("final step output does not match the original draft")
    if _digest(final) != _digest(model_output):
        raise PlanError("final step output does not match the model draft")
    if plan["summary"] != plan_summary(trace):
        raise PlanError("plan summary does not match the trace")
    if plan["explain"] != explain_trace(trace):
        raise PlanError("plan explanation does not match the trace")
    return plan


__all__ = [
    "PLAN_KEYS",
    "STEP_KEYS",
    "PlanError",
    "explain_trace",
    "plan_summary",
    "run_agent_plan",
    "validate_output",
    "validate_plan",
]