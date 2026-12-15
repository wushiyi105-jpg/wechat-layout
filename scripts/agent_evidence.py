"""Run one synthetic Agent plan and write complete evidence for the WeChat layout sheet."""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.fixture_model import StubModel, build_output  # noqa: E402
from wechat_layout.domain.agent import run_agent_report  # noqa: E402
from wechat_layout.domain.facts import build_facts  # noqa: E402
from wechat_layout.domain.model import ModelConfig  # noqa: E402
from wechat_layout.domain.store import SheetStore  # noqa: E402


def _decisions(facts: dict[str, object]) -> list[str]:
    output = build_output(facts)
    output["summary"] = output["summary"] + " 复核后保留原结构。"
    claim = facts["claims"][0]["claim_id"]  # type: ignore[index]
    source = facts["sources"][0]["id"]  # type: ignore[index]
    steps = [
        {
            "action": "tool",
            "tool": "block_detail",
            "args": {"block_id": "NOPE"},
            "reason": "先试读一个不存在的块，验证失败恢复。",
        },
        {
            "action": "tool",
            "tool": "layout_overview",
            "args": {},
            "reason": "读取结构块、数字表述与敏感词总量。",
        },
        {
            "action": "tool",
            "tool": "claim_detail",
            "args": {"claim_id": claim},
            "reason": "核对第一条数字表述的来源支撑。",
        },
        {
            "action": "tool",
            "tool": "source_lookup",
            "args": {"source_id": source},
            "reason": "核对来源原文与版本。",
        },
        {"action": "final", "output": output, "reason": "证据足够，出终稿。"},
    ]
    return [json.dumps(item, ensure_ascii=False) for item in steps]


def main() -> int:
    case = json.loads((ROOT / "examples" / "wechat-layout-case.json").read_text("utf-8"))
    facts = build_facts(copy.deepcopy(case))
    target = os.environ.get("WECHAT_LAYOUT_AGENT_EVIDENCE", "").strip()
    if not target:
        target = str(
            Path(tempfile.mkdtemp(prefix="wechat-agent-evidence-")) / "agent-evidence.json"
        )
    os.environ["WECHAT_LAYOUT_AGENT_EVIDENCE"] = target
    store = SheetStore(Path(tempfile.mkdtemp(prefix="wechat-agent-db-")) / "sheets.db")
    try:
        with StubModel("unused") as stub:
            stub.queue.extend(_decisions(facts))
            config = ModelConfig(
                base_url=stub.base_url,
                api_key="synthetic-key",
                model="synthetic-agent",
                timeout=10,
            )
            record = run_agent_report(case, config=config, store=store)
            exchanges = copy.deepcopy(stub.exchanges)
    finally:
        store.close()

    payload_path = Path(target)
    payload = json.loads(payload_path.read_text("utf-8"))
    payload["review_id"] = record["report_id"]
    payload["exchanges"] = exchanges
    payload["html_sha256"] = record["digests"]["html_sha256"]
    payload["markdown_sha256"] = record["digests"]["markdown_sha256"]
    payload["trace_sha256"] = record["digests"]["plan_sha256"]
    payload_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    build = ROOT / "build"
    build.mkdir(parents=True, exist_ok=True)
    (build / "agent-plan.json").write_text(
        json.dumps(record["plan"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (build / "agent-review.json").write_text(
        json.dumps(record["payload"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (build / "agent-review.md").write_text(record["markdown"], encoding="utf-8")
    (build / "agent-http-exchanges.json").write_text(
        json.dumps(exchanges, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"review_id={record['report_id']}")
    print(f"gate={record['marks']['passed']} checks={record['marks']['checks_count']}")
    print(
        f"steps={payload['step_count']} tools={payload['tools']} calls={payload['tool_calls']}"
    )
    print(f"plan_sha256={payload['plan_sha256']}")
    print(f"final_sha256={payload['final_sha256']}")
    print(f"trace_sha256={payload['trace_sha256']}")
    print(f"exchanges={len(exchanges)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())