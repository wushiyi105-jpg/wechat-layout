"""HTML and Markdown rendering for the WeChat layout sheet."""
from __future__ import annotations

from typing import Any

from wechat_layout.domain import spec


def _fmt_pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(cell.replace("|", "\\|") for cell in row) + " |")
    return lines


def _preview(text: str, limit: int = 34) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[:limit] + "…"


def render_sections_html(output: dict[str, Any]) -> str:
    return "\n".join(str(section.get("html", "")) for section in output["layout"])


def render_html(facts: dict[str, Any], output: dict[str, Any], meta: dict[str, Any]) -> str:
    """Build the pasteable WeChat article: inline styles only, no external assets."""
    style = facts["style"]
    spacing = {"compact": ("14px", "1.75"), "normal": ("20px", "1.9"), "loose": ("28px", "2.0")}
    gap, line_height = spacing[style["density"]]
    account = facts["account"]["name"] or "公众号"
    author = facts["article"]["author"] or facts["account"]["owner"] or account
    font = style["font"]
    body = (
        f"max-width:677px;margin:0 auto;padding:28px 18px 32px;background:#FFFFFF;"
        f"font-family:'{font}','PingFang SC','Helvetica Neue',Arial,sans-serif;"
        f"color:#2F2F2F;font-size:16px;line-height:{line_height};letter-spacing:.3px;"
    )
    header = (
        f'<h1 style="margin:0 0 10px;font-size:23px;line-height:1.5;font-weight:700;'
        f'color:{style["primary"]};">{_escape(output["title"]["text"])}</h1>\n'
        f'<p style="margin:0 0 6px;font-size:13px;color:#8A8F99;">'
        f'{_escape(account)} · {_escape(author)} · 排版稿 {_escape(meta["report_id"])}</p>\n'
        f'<section style="margin:0 0 8px;border-top:2px solid {style["accent"]};'
        f'width:64px;"></section>'
    )
    parts = [f'<div style="{body}">', header, render_sections_html(output)]
    disclaimer = facts["constraints"]["disclaimer"]
    if disclaimer:
        parts.append(
            '<section style="margin:28px 0 0;padding:12px 14px;background:#FAFAF7;'
            'border-radius:6px;">'
            '<p style="margin:0;font-size:13px;line-height:1.7;color:#7A7F87;">'
            f"{_escape(disclaimer)}</p></section>"
        )
    parts.append(
        f'<p style="margin:18px 0 0;font-size:12px;color:#A6ABB3;">'
        f"来源核对与敏感词处理见排版单 {_escape(meta['report_id'])}"
        f"（{len(facts['sources'])} 份来源）。</p>"
    )
    parts.append("</div>")
    return "\n".join(parts) + "\n"


def _escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def render_markdown(facts: dict[str, Any], output: dict[str, Any], meta: dict[str, Any]) -> str:
    counts = facts["counts"]
    anchors = facts["anchors"]
    claims = {claim["claim_id"]: claim for claim in facts["claims"]}
    verdicts = [claim["verdict"] for claim in output["claims"]]
    supported = verdicts.count(spec.VERDICT_SUPPORTED)
    unverified = verdicts.count(spec.VERDICT_UNVERIFIED)
    conflict = verdicts.count(spec.VERDICT_CONFLICT)

    lines: list[str] = []
    lines.append(f"# {spec.ARTIFACT_KIND} · {facts['account']['name']}")
    lines.append("")
    lines.append(
        f"- 排版单编号：`{meta['report_id']}`　版本：v{meta['version']}　状态：{meta['status']}"
    )
    lines.append(
        f"- 公众号：{facts['account']['name']}　栏目：{facts['account']['position']}　"
        f"口径：{facts['policy']['version']}　样式：{facts['style']['theme']} / "
        f"{facts['style']['density']}"
    )
    lines.append(
        f"- 门禁：{meta['gate_checks']} 项 / 未通过 {len(meta['gate_failed'])} 项　"
        f"模型请求：{meta['model_requests']} 次"
    )
    lines.append("")

    lines.append("## 1. 排版结论")
    lines.append("")
    lines.append(output["summary"])
    lines.append("")
    lines.append(
        f"程序口径：{anchors['word_text']}、{anchors['block_text']}；{anchors['claim_text']}，"
        f"其中来源支撑 {supported} 条、待补来源 {unverified} 条、来源冲突 {conflict} 条；"
        f"{anchors['term_text']}。"
    )
    lines.append("")

    lines.append("## 2. 原文结构与字数")
    lines.append("")
    lines.append(
        f"稿件 {counts['chars']} 个字符 / {counts['words']} 字，"
        f"拆成 {counts['blocks']} 个结构块："
        f"小标题 {counts['headings']} 个、段落 {counts['paragraphs']} 段、"
        f"引用 {counts['quotes']} 段、"
        f"清单 {counts['list_blocks']} 组（{counts['list_items']} 条）、"
        f"图注 {counts['figures']} 条。"
    )
    lines.append("")
    lines.extend(
        _table(
            ["块", "类型", "字数", "内容"],
            [
                [
                    block["block_id"],
                    block["label"],
                    str(block["words"]),
                    _preview(block["text"]),
                ]
                for block in facts["blocks"]
            ],
        )
    )
    lines.append("")

    lines.append("## 3. 事实核对")
    lines.append("")
    lines.append("带数字的句子由程序逐条抽出，数字原样保留在成品里，模型只给来源结论。")
    lines.append("")
    rows = []
    for claim in output["claims"]:
        expected = claims.get(claim["claim_id"], {})
        sources = "、".join(claim["source_ids"]) or "—"
        rows.append(
            [
                claim["claim_id"],
                str(expected.get("block_id", "")),
                _preview(str(expected.get("sentence", "")), 40),
                "、".join(expected.get("numbers", [])),
                spec.VERDICT_LABELS.get(claim["verdict"], claim["verdict"]),
                sources,
            ]
        )
    lines.extend(_table(["编号", "所在块", "原文句子", "数字", "结论", "引用来源"], rows))
    lines.append("")

    lines.append("## 4. 排版结构")
    lines.append("")
    lines.extend(
        _table(
            ["版块", "类型", "覆盖块", "说明"],
            [
                [
                    section["section_id"],
                    spec.KIND_LABELS.get(section["kind"], section["kind"]),
                    "、".join(section["block_ids"]),
                    section["note"],
                ]
                for section in output["layout"]
            ],
        )
    )
    lines.append("")

    lines.append("## 5. 敏感词与合规")
    lines.append("")
    if facts["terms"]:
        handled = {term["term"]: term for term in output["terms"]}
        rows = []
        for item in facts["terms"]:
            action = handled.get(item["term"], {})
            rows.append(
                [
                    item["term"],
                    str(item["count"]),
                    "、".join(item["fields"]),
                    spec.TERM_LABELS.get(action.get("action", ""), "未处理"),
                    action.get("note", ""),
                ]
            )
        lines.extend(_table(["词", "次数", "位置", "处理", "说明"], rows))
    else:
        lines.append("程序未在标题与正文里命中敏感词。")
    lines.append("")

    lines.append("## 6. 标题与摘要（模型）")
    lines.append("")
    lines.append(
        f"- 标题（{len(output['title']['text'])} 字）：{output['title']['text']}"
        f"　理由：{output['title']['reason']}"
    )
    lines.append(
        f"- 摘要（{len(output['digest']['text'])} 字）：{output['digest']['text']}"
        f"　理由：{output['digest']['reason']}"
    )
    lines.append("")

    lines.append("## 7. 风险提示与门禁")
    lines.append("")
    lines.append("自检：")
    for item in output["checks"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("风险：")
    for item in output["risks"]:
        lines.append(f"- {item}")
    lines.append("")
    gate_lines = [
        f"{check['id']} {'通过' if check['ok'] else '未通过'}" for check in meta.get("checks", [])
    ]
    lines.append("门禁：" + ("、".join(gate_lines) if gate_lines else "未记录") + "。")
    lines.append("")

    lines.append("## 8. 来源与摘要")
    lines.append("")
    lines.append(f"- 输入摘要：`{meta['input_sha256']}`")
    lines.append(f"- 成品摘要：`{meta['html_sha256']}`")
    if meta.get("final_sha256"):
        lines.append(f"- 终稿摘要：`{meta['final_sha256']}`")
    if meta.get("plan_sha256"):
        lines.append(f"- 计划摘要：`{meta['plan_sha256']}`")
    lines.append(f"- 阶段：`{meta.get('stage', 'base')}`　编辑：{meta.get('edited', False)}")
    if meta.get("edit_log"):
        lines.append(f"- 编辑记录：{len(meta['edit_log'])} 条，已按模型稿逐条重放")
    for source in meta["sources"]:
        lines.append(
            f"- 来源：{source['name']}（{source['version']}，{source['kind']}）"
        )
    lines.append(
        f"- 统计：块 {counts['blocks']} 个 / 字 {counts['words']} 个 / 数字表述 "
        f"{counts['claims']} 条（可核 {counts['verifiable']} 条）/ 敏感词 {counts['terms']} 个"
    )
    lines.append(
        f"- 成品：{meta['html_bytes']} 字节 HTML，{len(output['layout'])} 个版块，"
        f"正文与稿件逐字一致"
    )
    lines.append("")
    lines.append(
        "> 排版单只负责结构与事实核对，不替作者改事实表述；样例数据为合成数据，"
        "正式使用须替换为授权稿件并标注来源版本。"
    )
    return "\n".join(lines) + "\n"


__all__ = ["render_html", "render_markdown", "render_sections_html"]
