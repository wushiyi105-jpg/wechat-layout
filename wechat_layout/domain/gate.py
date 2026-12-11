"""Twenty gates over the model layout for wechat_layout."""
from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any

from wechat_layout.domain import spec
from wechat_layout.domain.facts import normalize, number_tokens

ID_PATTERN = re.compile(r"[A-Z]{2,6}-[0-9][0-9A-Z.\-]*")
DATE_PATTERN = re.compile(r"\d{4}[-./]\d{1,2}(?:[-./]\d{1,2})?")
NUMBER = re.compile(r"\d+(?:\.\d+)?")
TOLERANCE = 0.005


class _TextCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_text(html: str) -> str:
    """Visible text of an HTML fragment."""
    collector = _TextCollector()
    collector.feed(html)
    collector.close()
    return "".join(collector.parts)


def _sections(output: dict[str, Any]) -> list[dict[str, Any]]:
    raw = output.get("layout")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _claims(output: dict[str, Any]) -> list[dict[str, Any]]:
    raw = output.get("claims")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _terms(output: dict[str, Any]) -> list[dict[str, Any]]:
    raw = output.get("terms")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _text_item(output: dict[str, Any], key: str) -> dict[str, Any]:
    value = output.get(key)
    return value if isinstance(value, dict) else {}


def _within(value: Any, bounds: tuple[int, int]) -> bool:
    return isinstance(value, str) and bounds[0] <= len(value) <= bounds[1]


def _scrub(text: str) -> str:
    text = DATE_PATTERN.sub(" ", text)
    return ID_PATTERN.sub(" ", text)


def _prose(output: dict[str, Any]) -> list[str]:
    values: list[str] = []
    summary = output.get("summary")
    if isinstance(summary, str):
        values.append(summary)
    for key in ("title", "digest"):
        item = _text_item(output, key)
        for field in ("text", "reason"):
            if isinstance(item.get(field), str):
                values.append(item[field])
    for section in _sections(output):
        if isinstance(section.get("note"), str):
            values.append(section["note"])
    for claim in _claims(output):
        if isinstance(claim.get("note"), str):
            values.append(claim["note"])
    for term in _terms(output):
        if isinstance(term.get("note"), str):
            values.append(term["note"])
    for key in ("checks", "risks"):
        raw = output.get(key)
        if isinstance(raw, list):
            values.extend(item for item in raw if isinstance(item, str))
    return values


def check_output(output: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    """Run all 20 gates and report every failure."""
    checks: list[dict[str, Any]] = []

    def add(check_id: str, ok: bool, message: str) -> None:
        checks.append({"id": check_id, "ok": bool(ok), "message": message})

    sections = _sections(output)
    claims_out = _claims(output)
    terms_out = _terms(output)
    blocks = facts["blocks"]
    block_by_id = {block["block_id"]: block for block in blocks}
    block_ids_all = [block["block_id"] for block in blocks]
    claim_by_id = {claim["claim_id"]: claim for claim in facts["claims"]}
    summary = output.get("summary") if isinstance(output.get("summary"), str) else ""
    html_all = "\n".join(str(section.get("html", "")) for section in sections)
    text_all = normalize(html_text(html_all))
    prose = "\n".join(_prose(output))

    low, high = spec.LIMITS["summary"]
    add("G1-1", low <= len(summary) <= high, f"summary length {len(summary)} not in {low}-{high}")

    fields_ok = all(set(section) == set(spec.SECTION_KEYS) for section in sections)
    ids = [section.get("section_id") for section in sections]
    ids_ok = all(isinstance(item, str) and re.fullmatch(r"S-\d{2}", item) for item in ids)
    kinds_ok = all(section.get("kind") in spec.KINDS for section in sections)
    add(
        "G1-2",
        spec.SECTIONS_MIN <= len(sections) <= spec.SECTIONS_MAX
        and fields_ok
        and ids_ok
        and kinds_ok
        and len(set(ids)) == len(ids),
        f"sections={len(sections)} fields={fields_ok} ids={ids_ok} kinds={kinds_ok}",
    )

    section_html_ok = True
    for section in sections:
        html = section.get("html")
        if not isinstance(html, str) or not html.strip().startswith("<section"):
            section_html_ok = False
            continue
        if not re.match(r'<section\b[^>]*\bstyle="[^"]+"', html.strip()):
            section_html_ok = False
        text = html_text(html)
        if not _within(text.strip(), spec.LIMITS["section_text"]):
            section_html_ok = False
    add("G1-3", section_html_ok and bool(sections), "section markup or inline style missing")

    notes_ok = all(_within(section.get("note"), spec.LIMITS["note"]) for section in sections)
    add("G1-4", notes_ok and bool(sections), "section note length out of 12-80")

    lowered = html_all.lower()
    bad_tags = [pattern for pattern in spec.TAG_PATTERNS if pattern in lowered]
    bad_links = [pattern for pattern in spec.EXTERNAL_PATTERNS if pattern in lowered]
    add("G1-5", not bad_tags and not bad_links, f"tags={bad_tags} links={bad_links}")

    block_ids = [bid for section in sections for bid in section.get("block_ids", [])]
    unknown = [bid for bid in block_ids if bid not in block_by_id]
    add(
        "G2-1",
        bool(block_ids)
        and not unknown
        and len(block_ids) == len(set(block_ids))
        and block_ids == block_ids_all,
        f"unknown={unknown} count={len(block_ids)}/{len(block_ids_all)}",
    )

    keep_ok = True
    for section in sections:
        text = normalize(html_text(str(section.get("html", ""))))
        for bid in section.get("block_ids", []):
            block = block_by_id.get(bid)
            if block is None or normalize(block["text"]) not in text:
                keep_ok = False
    add("G2-2", keep_ok and bool(sections), "block text is not preserved verbatim")

    claim_ids = [claim.get("claim_id") for claim in claims_out]
    claim_ok = (
        sorted(claim_ids) == sorted(claim_by_id)
        and all(claim.get("verdict") in spec.VERDICTS for claim in claims_out)
        and all(isinstance(claim.get("source_ids"), list) for claim in claims_out)
        and all(_within(claim.get("note"), spec.LIMITS["claim_note"]) for claim in claims_out)
    )
    add("G2-3", claim_ok, f"claim ids={claim_ids} expected={list(claim_by_id)}")

    term_names = [term.get("term") for term in terms_out]
    term_ok = (
        len(term_names) == len(set(term_names))
        and set(term_names) == {term["term"] for term in facts["terms"]}
        and all(term.get("action") in spec.TERM_ACTIONS for term in terms_out)
        and all(_within(term.get("note"), spec.LIMITS["term_note"]) for term in terms_out)
    )
    add("G2-4", term_ok, f"terms={term_names}")

    title = _text_item(output, "title")
    digest = _text_item(output, "digest")
    title_limit = min(facts["constraints"]["title_max_chars"], 64)
    digest_limit = min(facts["constraints"]["digest_max_chars"], 120)
    title_ok = (
        set(title) == set(spec.TITLE_KEYS)
        and spec.TITLE_MIN <= len(str(title.get("text", ""))) <= title_limit
        and _within(title.get("reason"), spec.LIMITS["title_reason"])
    )
    digest_ok = (
        set(digest) == set(spec.TITLE_KEYS)
        and spec.DIGEST_MIN <= len(str(digest.get("text", ""))) <= digest_limit
        and _within(digest.get("reason"), spec.LIMITS["digest_reason"])
    )
    add("G3-1", title_ok and digest_ok, f"title={title_ok} digest={digest_ok}")

    missing_numbers: list[str] = []
    html_numbers = number_tokens(html_text(html_all))
    for claim in facts["claims"]:
        for number in claim["numbers"]:
            if number not in html_numbers:
                missing_numbers.append(f"{claim['claim_id']}:{number}")
    add("G3-2", not missing_numbers, f"numbers missing from html: {missing_numbers}")

    anchors = facts["anchors"]
    section_anchor = f"排成 {len(sections)} 个版块"
    anchor_ok = all(
        anchors[key] in summary
        for key in ("word_text", "block_text", "claim_text", "term_text")
    ) and section_anchor in summary
    add(
        "G3-3",
        anchor_ok,
        f"summary anchors word/block/claim/term/section={anchor_ok}",
    )

    banned = [term for term in facts["constraints"]["banned_terms"] if term in prose]
    model_text = str(title.get("text", "")) + str(digest.get("text", ""))
    banned_model = [term for term in facts["constraints"]["banned_terms"] if term in model_text]
    add(
        "G3-4",
        not banned_model,
        f"banned terms in title/digest: {banned_model} (prose hits {banned})",
    )

    source_ids = {source["id"] for source in facts["sources"]}
    cited = [sid for claim in claims_out for sid in claim.get("source_ids", [])]
    unknown_sources = [sid for sid in cited if sid not in source_ids]
    add("G4-1", not unknown_sources, f"unknown source ids: {unknown_sources}")

    verdict_ok = True
    for claim in claims_out:
        expected = claim_by_id.get(claim.get("claim_id"))
        if expected is None:
            verdict_ok = False
            continue
        cited_sources = [
            source for source in facts["sources"] if source["id"] in claim.get("source_ids", [])
        ]
        supported = [
            source
            for source in cited_sources
            if number_tokens(source["text"]) >= set(expected["numbers"])
        ]
        verdict = claim.get("verdict")
        if verdict == spec.VERDICT_SUPPORTED:
            verdict_ok = verdict_ok and bool(supported)
        elif verdict == spec.VERDICT_UNVERIFIED:
            verdict_ok = verdict_ok and not claim.get("source_ids")
        elif verdict == spec.VERDICT_CONFLICT:
            verdict_ok = verdict_ok and bool(cited_sources) and not supported
        else:
            verdict_ok = False
    add("G4-2", verdict_ok, "supported claims need a source that really carries the numbers")

    hits = [phrase for phrase in spec.FORBIDDEN_PHRASES if phrase in prose]
    add("G5-1", not hits, f"forbidden phrases: {hits}")

    checks_raw = output.get("checks")
    risks_raw = output.get("risks")
    checks_min, checks_max = spec.CHECKS_LIMITS["count"]
    risks_min, risks_max = spec.RISKS_LIMITS["count"]
    checks_ok = (
        isinstance(checks_raw, list)
        and checks_min <= len(checks_raw) <= checks_max
        and all(_within(item, spec.CHECKS_LIMITS["text"]) for item in checks_raw)
    )
    risks_ok = (
        isinstance(risks_raw, list)
        and risks_min <= len(risks_raw) <= risks_max
        and all(_within(item, spec.RISKS_LIMITS["text"]) for item in risks_raw)
    )
    add("G6-1", checks_ok and risks_ok, f"checks={checks_ok} risks={risks_ok}")

    kinds = [section.get("kind") for section in sections]
    lead_ok = bool(sections) and sections[0].get("kind") == spec.KIND_LEAD
    first_block_ok = bool(sections) and sections[0].get("block_ids", [None])[0] == block_ids_all[0]
    add(
        "G6-2",
        lead_ok and first_block_ok and len(set(kinds)) >= 3,
        f"lead={lead_ok} first_block={first_block_ok} kinds={len(set(kinds))}",
    )

    allowed = list(facts["allowed_numbers"])
    bad_numbers: list[str] = []
    for token in NUMBER.findall(_scrub(prose)):
        value = float(token)
        if not any(abs(value - candidate) <= TOLERANCE for candidate in allowed):
            bad_numbers.append(token)
    add("G7-1", not bad_numbers, f"numbers outside whitelist: {sorted(set(bad_numbers))}")

    draft_text = normalize("".join(block["text"] for block in facts["blocks"]))
    add("G7-2", text_all == draft_text, "assembled text differs from the draft")

    failed = [check["id"] for check in checks if not check["ok"]]
    messages = [f"{check['id']}: {check['message']}" for check in checks if not check["ok"]]
    return {
        "passed": not failed,
        "failed": failed,
        "messages": messages,
        "checks_count": len(checks),
        "checks": checks,
    }


def run_gate(output: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    """Alias kept for callers that name the entry point after the gate."""
    return check_output(output, facts)


__all__ = ["check_output", "html_text", "run_gate"]
