"""Fact-layer tests: blocks, claims, terms and hard limits."""
from __future__ import annotations

from typing import Any

import pytest

from wechat_layout.domain import spec
from wechat_layout.domain.facts import (
    FactsError,
    build_facts,
    normalize,
    number_tokens,
    parse_blocks,
    word_count,
)


def test_blocks_are_numbered_and_typed(facts: dict[str, Any]) -> None:
    blocks = facts["blocks"]
    assert [block["block_id"] for block in blocks][:3] == ["B-01", "B-02", "B-03"]
    assert len(blocks) == 12
    kinds = [block["kind"] for block in blocks]
    assert kinds.count(spec.BLOCK_HEADING) == 3
    assert kinds.count(spec.BLOCK_PARAGRAPH) == 6
    assert kinds.count(spec.BLOCK_LIST) == 1
    assert kinds.count(spec.BLOCK_QUOTE) == 1
    assert kinds.count(spec.BLOCK_FIGURE) == 1


def test_list_block_keeps_items(facts: dict[str, Any]) -> None:
    lists = [block for block in facts["blocks"] if block["kind"] == spec.BLOCK_LIST]
    assert len(lists) == 1
    assert len(lists[0]["items"]) == 3
    assert lists[0]["text"].count("\n") == 2


def test_heading_markers_are_stripped(facts: dict[str, Any]) -> None:
    headings = [block for block in facts["blocks"] if block["kind"] == spec.BLOCK_HEADING]
    assert headings[0]["text"] == "一、先把动作拆开"
    assert not headings[0]["text"].startswith("#")


def test_word_count_mixes_cjk_and_tokens() -> None:
    assert word_count("中文 48 小时") == 5
    assert word_count("abc def") == 2


def test_claim_ids_follow_block_order(facts: dict[str, Any]) -> None:
    claims = facts["claims"]
    assert [claim["claim_id"] for claim in claims] == [f"C-{i:02d}" for i in range(1, 9)]
    assert claims[0]["numbers"] == ["48", "12"]
    assert claims[0]["block_id"] == "B-01"


def test_figure_labels_are_not_claims(facts: dict[str, Any]) -> None:
    figure = next(block for block in facts["blocks"] if block["kind"] == spec.BLOCK_FIGURE)
    assert figure["text"].startswith("[图1]")
    assert all(claim["block_id"] != figure["block_id"] for claim in facts["claims"])


def test_number_tokens_keep_decimals_apart() -> None:
    tokens = number_tokens("超时率 2.1% 与 2 个复核位")
    assert "2.1%" in tokens
    assert "2" in tokens
    assert "2.1" not in tokens


def test_verifiable_counts_supported_claims(facts: dict[str, Any]) -> None:
    assert facts["counts"]["claims"] == 8
    assert facts["counts"]["verifiable"] == 5
    assert facts["anchors"]["claim_text"] == "核对 8 条数字表述"
    assert facts["anchors"]["word_text"] == "全文 346 字"


def test_terms_are_found_in_title_and_draft(facts: dict[str, Any]) -> None:
    terms = {item["term"]: item for item in facts["terms"]}
    assert set(terms) == {"最", "第一"}
    assert terms["最"]["count"] == 1
    assert facts["anchors"]["term_text"] == "敏感词命中 2 处"


def test_parse_blocks_needs_no_case_wrapper() -> None:
    blocks = parse_blocks("第一段。\n\n## 小标题\n\n- 要点一\n- 要点二\n")
    assert [block["kind"] for block in blocks] == [
        spec.BLOCK_PARAGRAPH,
        spec.BLOCK_HEADING,
        spec.BLOCK_LIST,
    ]


def test_short_draft_is_rejected(case: dict[str, Any]) -> None:
    case["facts"]["article"]["draft"] = "太短。"
    with pytest.raises(FactsError):
        build_facts(case)


def test_bad_style_color_is_rejected(case: dict[str, Any]) -> None:
    case["facts"]["style"]["primary"] = "blue"
    with pytest.raises(FactsError) as excinfo:
        build_facts(case)
    assert "primary" in str(excinfo.value)


def test_title_limit_above_platform_cap_is_rejected(case: dict[str, Any]) -> None:
    case["facts"]["constraints"]["title_max_chars"] = 80
    with pytest.raises(FactsError) as excinfo:
        build_facts(case)
    assert "64" in str(excinfo.value)


def test_word_budget_is_enforced(case: dict[str, Any]) -> None:
    case["facts"]["constraints"]["max_words"] = 100
    with pytest.raises(FactsError) as excinfo:
        build_facts(case)
    assert "limit" in str(excinfo.value)


def test_duplicate_source_id_is_rejected(case: dict[str, Any]) -> None:
    case["sources"][1]["id"] = case["sources"][0]["id"]
    with pytest.raises(FactsError) as excinfo:
        build_facts(case)
    assert "duplicated" in str(excinfo.value)


def test_normalize_drops_all_whitespace() -> None:
    assert normalize(" 一 二\n三 ") == "一二三"
