"""Gate tests: each of the twenty checks must be able to fail."""
from __future__ import annotations

import copy
from typing import Any

from tests.fixture_model import build_output
from wechat_layout.domain.gate import check_output


def _output(facts: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(build_output(facts))


def test_clean_output_passes_every_gate(facts: dict[str, Any]) -> None:
    gate = check_output(build_output(facts), facts)
    assert gate["passed"] is True, gate["messages"]
    assert gate["checks_count"] == 20
    assert gate["failed"] == []


def test_changed_block_text_breaks_verbatim_rule(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["layout"][0]["html"] = output["layout"][0]["html"].replace("48 小时", "四十八小时")
    gate = check_output(output, facts)
    assert "G2-2" in gate["failed"]
    assert "G7-2" in gate["failed"]


def test_script_tag_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["layout"][1]["html"] = output["layout"][1]["html"].replace(
        "</section>", '<script>alert(1)</script></section>'
    )
    gate = check_output(output, facts)
    assert "G1-5" in gate["failed"]


def test_external_image_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["layout"][5]["html"] = output["layout"][5]["html"].replace(
        "</section>", '<img src="https://example.invalid/a.png"></section>'
    )
    gate = check_output(output, facts)
    assert "G1-5" in gate["failed"]


def test_section_without_inline_style_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["layout"][2]["html"] = output["layout"][2]["html"].replace(' style="', ' data-s="', 1)
    gate = check_output(output, facts)
    assert "G1-3" in gate["failed"]


def test_missing_block_coverage_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["layout"][2]["block_ids"] = []
    gate = check_output(output, facts)
    assert "G2-1" in gate["failed"]


def test_supported_claim_needs_matching_source(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["claims"][0]["source_ids"] = ["SRC-01"]
    gate = check_output(output, facts)
    assert "G4-2" in gate["failed"]


def test_unverified_claim_must_not_cite_sources(facts: dict[str, Any]) -> None:
    output = _output(facts)
    unverified = next(claim for claim in output["claims"] if claim["verdict"] == "unverified")
    unverified["source_ids"] = ["SRC-02"]
    gate = check_output(output, facts)
    assert "G4-2" in gate["failed"]


def test_conflict_claim_can_cite_a_non_supporting_source(facts: dict[str, Any]) -> None:
    output = _output(facts)
    claim = output["claims"][1]
    claim["verdict"] = "conflict"
    claim["source_ids"] = ["SRC-02"]
    claim["note"] = "月报口径与稿件不一致，需要作者确认后改用运营口径。"
    gate = check_output(output, facts)
    assert gate["passed"] is True, gate["messages"]


def test_unknown_source_id_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["claims"][0]["source_ids"] = ["SRC-99"]
    gate = check_output(output, facts)
    assert "G4-1" in gate["failed"]


def test_summary_must_carry_program_anchors(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["summary"] = output["summary"].replace(facts["anchors"]["word_text"], "全文若干字")
    gate = check_output(output, facts)
    assert "G3-3" in gate["failed"]


def test_section_count_anchor_must_match(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["summary"] = output["summary"].replace("排成 7 个版块", "排成 6 个版块")
    gate = check_output(output, facts)
    assert "G3-3" in gate["failed"]


def test_banned_term_in_title_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["title"]["text"] = "行业内第一的三仓动线重排与履约提速"
    gate = check_output(output, facts)
    assert "G3-4" in gate["failed"]


def test_unhandled_term_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["terms"] = output["terms"][:1]
    gate = check_output(output, facts)
    assert "G2-4" in gate["failed"]


def test_missing_claim_row_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["claims"] = output["claims"][:7]
    gate = check_output(output, facts)
    assert "G2-3" in gate["failed"]


def test_short_claim_note_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["claims"][0]["note"] = "太短"
    gate = check_output(output, facts)
    assert "G2-3" in gate["failed"]


def test_forbidden_phrase_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["risks"][0] = "该口径可以保证稳赚不赔，发布前无需再核对任何来源记录。"
    gate = check_output(output, facts)
    assert "G5-1" in gate["failed"]


def test_invented_number_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["summary"] = output["summary"] + "补充一句：本稿共 98765 位读者读过。"
    gate = check_output(output, facts)
    assert "G7-1" in gate["failed"]


def test_too_few_sections_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["layout"] = output["layout"][:3]
    output["layout"][0]["block_ids"] = [
        block["block_id"] for block in facts["blocks"]
    ]
    gate = check_output(output, facts)
    assert "G1-2" in gate["failed"]


def test_too_many_checks_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["checks"] = output["checks"] * 3
    gate = check_output(output, facts)
    assert "G6-1" in gate["failed"]


def test_lead_must_come_first(facts: dict[str, Any]) -> None:
    output = _output(facts)
    output["layout"][0]["kind"] = "body"
    gate = check_output(output, facts)
    assert "G6-2" in gate["failed"]


def test_removed_number_from_html_is_rejected(facts: dict[str, Any]) -> None:
    output = _output(facts)
    for section in output["layout"]:
        section["html"] = section["html"].replace("18600 单", "一万八千六百单")
    gate = check_output(output, facts)
    assert "G3-2" in gate["failed"]
    assert "G2-2" in gate["failed"]
