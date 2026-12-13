"""Seed one deterministic layout sheet for UI screenshots and manual smoke checks."""
from __future__ import annotations

import copy
import json
import sys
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

    store = SheetStore()
    try:
        record = run_agent_report(case, decide=decide, store=store)
    finally:
        store.close()
    print(f"report_id={record['report_id']}")
    print(f"gate={record['marks']['passed']} sections={record['section_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
