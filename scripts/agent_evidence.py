"""Run one synthetic Agent plan and write evidence for the WeChat layout sheet."""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.fixture_model import build_output  # noqa: E402
from wechat_layout.domain.agent import run_agent_report  # noqa: E402
from wechat_layout.domain.facts import build_facts  # noqa: E402
from wechat_layout.domain.store import SheetStore  # noqa: E402


def main() -> int:
    case = json.loads((ROOT / "examples" / "wechat-layout-case.json").read_text("utf-8"))
    facts = build_facts(copy.deepcopy(case))
    output = build_output(facts)

    def decide(state, trace):
        if state["step"] == 1:
            return {
                "action": "tool",
                "tool": "layout_overview",
                "args": {},
                "reason": "先读结构块、数字表述与敏感词总量。",
            }
        if state["step"] == 2:
            return {
                "action": "tool",
                "tool": "claim_detail",
                "args": {"claim_id": facts["claims"][0]["claim_id"]},
                "reason": "核对第一条数字表述的来源支撑。",
            }
        return {"action": "final", "output": copy.deepcopy(output), "reason": "证据足够，出终稿。"}

    target = os.environ.get("WECHAT_LAYOUT_AGENT_EVIDENCE", "").strip()
    if not target:
        target = str(
            Path(tempfile.mkdtemp(prefix="wechat-agent-evidence-")) / "agent-evidence.json"
        )
    os.environ["WECHAT_LAYOUT_AGENT_EVIDENCE"] = target
    store = SheetStore(Path(tempfile.mkdtemp(prefix="wechat-agent-db-")) / "sheets.db")
    try:
        record = run_agent_report(case, decide=decide, store=store)
    finally:
        store.close()
    payload = json.loads(Path(target).read_text("utf-8"))
    print(f"report_id={record['report_id']}")
    print(f"gate={record['marks']['passed']} checks={record['marks']['checks_count']}")
    print(f"steps={payload['step_count']} tools={payload['tools']} calls={payload['tool_calls']}")
    print(f"plan_sha256={payload['plan_sha256']}")
    print(f"final_sha256={payload['final_sha256']}")
    print(f"trace_sha256={payload['trace_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
