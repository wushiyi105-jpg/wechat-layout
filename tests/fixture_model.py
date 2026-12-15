"""Deterministic stand-in for the runtime model, shared by tests and smoke scripts."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from wechat_layout.domain import spec
from wechat_layout.domain.facts import number_tokens

P_STYLE = "margin:0 0 14px;font-size:16px;line-height:1.9;color:#2F2F2F;"
H_STYLE = (
    "margin:26px 0 10px;font-size:19px;font-weight:700;line-height:1.6;color:#1F4E79;"
)
LEAD_STYLE = (
    "margin:0 0 22px;font-size:17px;font-weight:600;line-height:1.85;color:#1F4E79;"
)
QUOTE_STYLE = "margin:0;font-size:15px;line-height:1.8;color:#6B6255;"
ITEM_STYLE = "margin:0 0 8px;font-size:16px;line-height:1.85;color:#2F2F2F;"
FIG_STYLE = "margin:0;font-size:13px;line-height:1.7;color:#8A8F99;text-align:center;"

NOTES = {
    "lead": "开篇用导语块承接标题，字号略大，先给结论再展开。",
    "body": "正文按原段落顺序排版，小标题与段落同节，保持阅读节奏。",
    "list": "清单独立成节，保留三条要点，行距与正文一致。",
    "quote": "引用独立成节，用左侧强调色块区分口径来源。",
    "figure": "图注独立成节，居中灰字，避免与正文混淆。",
}


def group_sections(facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Group blocks into 4-8 sections, keeping the original order."""
    blocks = facts["blocks"]
    groups: list[dict[str, Any]] = [{"kind": spec.KIND_LEAD, "blocks": [blocks[0]]}]
    index = 1
    while index < len(blocks):
        block = blocks[index]
        kind = block["kind"]
        if kind == spec.BLOCK_HEADING:
            group = [block]
            index += 1
            while index < len(blocks) and blocks[index]["kind"] == spec.BLOCK_PARAGRAPH:
                group.append(blocks[index])
                index += 1
            groups.append({"kind": spec.KIND_BODY, "blocks": group})
        elif kind == spec.BLOCK_PARAGRAPH:
            group = []
            while index < len(blocks) and blocks[index]["kind"] == spec.BLOCK_PARAGRAPH:
                group.append(blocks[index])
                index += 1
            groups.append({"kind": spec.KIND_BODY, "blocks": group})
        elif kind == spec.BLOCK_QUOTE:
            groups.append({"kind": spec.KIND_QUOTE, "blocks": [block]})
            index += 1
        elif kind == spec.BLOCK_LIST:
            groups.append({"kind": spec.KIND_LIST, "blocks": [block]})
            index += 1
        else:
            groups.append({"kind": spec.KIND_FIGURE, "blocks": [block]})
            index += 1
    return groups


def section_html(kind: str, blocks: list[dict[str, Any]]) -> str:
    if kind == spec.KIND_LEAD:
        body = f'<p style="{LEAD_STYLE}">{blocks[0]["text"]}</p>'
        return f'<section style="margin:0 0 22px;">{body}</section>'
    if kind == spec.KIND_QUOTE:
        body = f'<p style="{QUOTE_STYLE}">{blocks[0]["text"]}</p>'
        return (
            '<section style="margin:22px 0;padding:12px 14px;background:#FAF7F0;'
            f'border-left:3px solid #E8A33D;border-radius:4px;">{body}</section>'
        )
    if kind == spec.KIND_LIST:
        items = "".join(
            f'<li style="{ITEM_STYLE}">{item}</li>' for item in blocks[0]["items"]
        )
        return (
            '<section style="margin:0 0 18px;padding:4px 0;">'
            f'<ul style="margin:0;padding-left:22px;">{items}</ul></section>'
        )
    if kind == spec.KIND_FIGURE:
        body = f'<p style="{FIG_STYLE}">{blocks[0]["text"]}</p>'
        return f'<section style="margin:18px 0;">{body}</section>'
    parts = []
    for block in blocks:
        if block["kind"] == spec.BLOCK_HEADING:
            parts.append(f'<h2 style="{H_STYLE}">{block["text"]}</h2>')
        else:
            parts.append(f'<p style="{P_STYLE}">{block["text"]}</p>')
    return '<section style="margin:0 0 18px;">' + "".join(parts) + "</section>"


def build_layout(facts: dict[str, Any]) -> list[dict[str, Any]]:
    layout: list[dict[str, Any]] = []
    for index, group in enumerate(group_sections(facts), start=1):
        block_ids = [block["block_id"] for block in group["blocks"]]
        layout.append(
            {
                "section_id": f"S-{index:02d}",
                "block_ids": block_ids,
                "kind": group["kind"],
                "html": section_html(group["kind"], group["blocks"]),
                "note": NOTES[group["kind"]],
            }
        )
    return layout


def _supporting_source(facts: dict[str, Any], numbers: list[str]) -> str | None:
    for source in facts["sources"]:
        if number_tokens(source["text"]) >= set(numbers):
            return source["id"]
    return None


def build_claims(facts: dict[str, Any]) -> list[dict[str, Any]]:
    claims = []
    for claim in facts["claims"]:
        source_id = _supporting_source(facts, claim["numbers"])
        if source_id:
            claims.append(
                {
                    "claim_id": claim["claim_id"],
                    "verdict": spec.VERDICT_SUPPORTED,
                    "source_ids": [source_id],
                    "note": f"来源原文同时出现 {'、'.join(claim['numbers'])}，可支撑该表述。",
                }
            )
        else:
            claims.append(
                {
                    "claim_id": claim["claim_id"],
                    "verdict": spec.VERDICT_UNVERIFIED,
                    "source_ids": [],
                    "note": f"现有来源未覆盖 {'、'.join(claim['numbers'])}，待补充记录后复核。",
                }
            )
    return claims


def build_terms(facts: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "term": item["term"],
            "action": spec.TERM_KEPT,
            "note": "正文保留作者原话，标题与摘要已规避该词，发布前由编辑确认。",
        }
        for item in facts["terms"]
    ]


def _summary(facts: dict[str, Any], sections: int) -> str:
    anchors = facts["anchors"]
    head = (
        f"这篇稿件{anchors['word_text']}，{anchors['block_text']}，程序{anchors['claim_text']}，"
        f"{anchors['term_text']}；按版块关系排成 {sections} 个版块，正文逐字未动。"
    )
    body = (
        "版块顺序与原文一致：导语先给结论，小标题带段落成节，清单、引用与图注各自独立，"
        "方便在公众号编辑器里整段粘贴后微调。事实核对只给结论，不改数字：能被来源原文覆盖的"
        "表述标为来源支撑，暂缺记录的标为待补来源，冲突项会单独列出。标题与摘要重新压过一遍，"
        "避开敏感词，正文里的表述保留作者原话，由编辑决定是否调整。"
    )
    tail = "发布前请复核来源版本与日期，样例数据均为合成数据。"
    text = head + body
    while len(text) < spec.LIMITS["summary"][0] + 12:
        text += tail
    return text


def build_output(facts: dict[str, Any]) -> dict[str, Any]:
    layout = build_layout(facts)
    checks = [
        "正文按块逐字保留，成品与稿件做过去空白比对，没有改字或漏段。",
        "每条数字表述都给了来源结论，标题与摘要不含敏感词。",
    ]
    risks = [
        "三条数字表述暂无来源覆盖，发布前需向运营补齐月报或试点记录。",
        "正文保留了作者的行业第一表述，属于口径风险，需编辑确认是否调整。",
    ]
    return {
        "summary": _summary(facts, len(layout)),
        "layout": layout,
        "claims": build_claims(facts),
        "title": {
            "text": "三仓动线重排：履约从 48 小时到 12 小时",
            "reason": "原标题偏长，压到三十字内并保留两个关键数字便于检索。",
        },
        "digest": {
            "text": "华南三仓把拣货与复核拆开，履约时长从 48 小时压到 12 小时，数字均有来源记录。",
            "reason": "摘要只留结论与两个数字，不复述细节，控制在公众号摘要长度内。",
        },
        "terms": build_terms(facts),
        "checks": checks,
        "risks": risks,
    }


def envelope(output: dict[str, Any] | str) -> dict[str, Any]:
    content = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)
    return {
        "id": "chatcmpl-synthetic",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
    }


class _Handler(BaseHTTPRequestHandler):
    output: dict[str, Any] | str = {}
    queue: list[dict[str, Any] | str] = []
    calls: list[dict[str, Any]] = []
    exchanges: list[dict[str, Any]] = []

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).calls.append(body)
        content = type(self).queue.pop(0) if type(self).queue else type(self).output
        response = envelope(content)
        type(self).exchanges.append(
            {
                "path": self.path,
                "authorization": self.headers.get("Authorization", ""),
                "request": body,
                "response": response,
            }
        )
        payload = json.dumps(response, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


class StubModel:
    """Local OpenAI-compatible endpoint returning one canned layout."""

    def __init__(self, output: dict[str, Any] | str) -> None:
        self.output = output
        self.queue: list[dict[str, Any] | str] = []
        self.calls: list[dict[str, Any]] = []
        self.exchanges: list[dict[str, Any]] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> StubModel:
        handler = type(
            "Handler",
            (_Handler,),
            {
                "output": self.output,
                "queue": self.queue,
                "calls": self.calls,
                "exchanges": self.exchanges,
            },
        )
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)

    @property
    def base_url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/v1"
