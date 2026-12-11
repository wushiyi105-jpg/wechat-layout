"""Deterministic facts for the WeChat layout sheet.

The program owns everything a reader could re-check: how the draft splits into
blocks, how many characters it has, which sentences carry numbers, where risky
terms appear, and which numbers are allowed in model prose.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from wechat_layout.domain import spec

CJK = re.compile(r"[\u4e00-\u9fff]")
LATIN = re.compile(r"[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*")
NUMBER = re.compile(r"\d+(?:\.\d+)?%?")
SENTENCE_SPLIT = re.compile(r"[。！？!?\n]")
HEADING = re.compile(r"^(#{2,3})\s+(.+)$")
QUOTE = re.compile(r"^>\s?(.*)$")
LIST = re.compile(r"^(?:[-*]|\d+[.)])\s+(.+)$")
FIGURE = re.compile(r"^\[(图[^\]]*)\]\s*(.*)$")


class FactsError(ValueError):
    """Raised when the case cannot produce a layout sheet."""


def normalize(text: str) -> str:
    """Drop all whitespace so block text can be compared with rendered HTML."""
    return "".join(text.split())


def word_count(text: str) -> int:
    """Count CJK characters plus latin/number tokens, the WeChat editor habit."""
    return len(CJK.findall(text)) + len(LATIN.findall(text))


def number_tokens(text: str) -> set[str]:
    """Numeric tokens exactly as written, so 2.1 and 2 stay different numbers."""
    return set(NUMBER.findall(text))


def _join_lines(lines: list[str]) -> str:
    out = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if out and (out[-1].isascii() and out[-1].isalnum()) and line[0].isascii():
            out += " " + line
        else:
            out += line
    return out


def _block(kind: str, text: str, items: list[str] | None = None) -> dict[str, Any]:
    return {
        "kind": kind,
        "label": spec.BLOCK_LABELS[kind],
        "text": text,
        "items": items or [],
        "chars": len(normalize(text)),
        "words": word_count(text),
    }


def parse_blocks(draft: str) -> list[dict[str, Any]]:
    """Split a draft into stable structural blocks."""
    blocks: list[dict[str, Any]] = []
    paragraph: list[str] = []
    quote: list[str] = []
    items: list[str] = []

    def flush_paragraph() -> None:
        text = _join_lines(paragraph)
        if text:
            blocks.append(_block(spec.BLOCK_PARAGRAPH, text))
        paragraph.clear()

    def flush_quote() -> None:
        text = _join_lines(quote)
        if text:
            blocks.append(_block(spec.BLOCK_QUOTE, text))
        quote.clear()

    def flush_list() -> None:
        if items:
            blocks.append(_block(spec.BLOCK_LIST, "\n".join(items), list(items)))
        items.clear()

    def flush_all() -> None:
        flush_paragraph()
        flush_quote()
        flush_list()

    for raw in draft.split("\n"):
        line = raw.rstrip()
        if not line.strip():
            flush_all()
            continue
        heading = HEADING.match(line.strip())
        if heading:
            flush_all()
            text = heading.group(2).strip()
            blocks.append(_block(spec.BLOCK_HEADING, text))
            continue
        quote_line = QUOTE.match(line.strip())
        if quote_line:
            flush_paragraph()
            flush_list()
            quote.append(quote_line.group(1))
            continue
        list_line = LIST.match(line.strip())
        if list_line:
            flush_paragraph()
            flush_quote()
            items.append(list_line.group(1).strip())
            continue
        figure = FIGURE.match(line.strip())
        if figure:
            flush_all()
            text = f"[{figure.group(1)}] {figure.group(2)}".strip()
            blocks.append(_block(spec.BLOCK_FIGURE, text))
            continue
        flush_quote()
        flush_list()
        paragraph.append(line)
    flush_all()

    for index, block in enumerate(blocks, start=1):
        block["block_id"] = f"B-{index:02d}"
        block["index"] = index
    return blocks


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in SENTENCE_SPLIT.split(text) if part.strip()]


def extract_claims(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collect every sentence that carries a number; ids follow block order."""
    claims: list[dict[str, Any]] = []
    for block in blocks:
        if block["kind"] == spec.BLOCK_FIGURE:
            continue
        for sentence in _sentences(block["text"]):
            numbers = NUMBER.findall(sentence)
            if not numbers:
                continue
            claims.append(
                {
                    "claim_id": f"C-{len(claims) + 1:02d}",
                    "block_id": block["block_id"],
                    "sentence": sentence,
                    "numbers": numbers,
                }
            )
    return claims


def extract_terms(texts: dict[str, str], terms: list[str]) -> list[dict[str, Any]]:
    """Locate risky terms with the fields they appear in."""
    found: list[dict[str, Any]] = []
    for term in terms:
        hits: list[str] = []
        count = 0
        for field, text in texts.items():
            hits_in_field = text.count(term)
            if hits_in_field:
                count += hits_in_field
                hits.append(field)
        if count:
            found.append({"term": term, "count": count, "fields": hits})
    return found


def _check_style(style: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(style, dict):
        raise FactsError("facts.style must be an object")
    theme = str(style.get("theme", "")).strip()
    if theme not in {"clean", "warm", "tech"}:
        raise FactsError("facts.style.theme must be clean, warm or tech")
    colors = {}
    for key in ("primary", "accent"):
        value = str(style.get(key, "")).strip()
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise FactsError(f"facts.style.{key} must be a #RRGGBB color")
        colors[key] = value.upper()
    density = str(style.get("density", "normal")).strip()
    if density not in {"compact", "normal", "loose"}:
        raise FactsError("facts.style.density must be compact, normal or loose")
    font = str(style.get("font", "PingFang SC")).strip() or "PingFang SC"
    return {"theme": theme, "primary": colors["primary"], "accent": colors["accent"],
            "density": density, "font": font}


def _check_constraints(constraints: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(constraints, dict):
        raise FactsError("facts.constraints must be an object")
    max_words = constraints.get("max_words", 2000)
    title_max = constraints.get("title_max_chars", 64)
    digest_max = constraints.get("digest_max_chars", 120)
    for name, value in (("max_words", max_words), ("title_max_chars", title_max),
                        ("digest_max_chars", digest_max)):
        if not isinstance(value, int) or value <= 0:
            raise FactsError(f"facts.constraints.{name} must be a positive integer")
    if title_max > 64:
        raise FactsError("WeChat title limit is 64 characters")
    if digest_max > 120:
        raise FactsError("WeChat digest limit is 120 characters")
    extra = constraints.get("banned_terms", [])
    if not isinstance(extra, list) or any(not isinstance(item, str) for item in extra):
        raise FactsError("facts.constraints.banned_terms must be a list of strings")
    terms: list[str] = []
    for term in list(spec.DEFAULT_BANNED_TERMS) + [item.strip() for item in extra]:
        if term and term not in terms:
            terms.append(term)
    disclaimer = str(constraints.get("disclaimer", "")).strip()
    return {
        "max_words": max_words,
        "title_max_chars": title_max,
        "digest_max_chars": digest_max,
        "banned_terms": terms,
        "disclaimer": disclaimer,
    }


def _check_sources(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise FactsError("sources must be a non-empty array")
    sources: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise FactsError(f"sources[{index}] must be an object")
        source_id = str(item.get("id", "")).strip()
        if not source_id.startswith("SRC-"):
            raise FactsError(f"sources[{index}].id must look like SRC-01")
        if source_id in seen:
            raise FactsError(f"duplicated source id: {source_id}")
        seen.add(source_id)
        name = str(item.get("name", "")).strip()
        version = str(item.get("version", "")).strip()
        text = str(item.get("text", "")).strip()
        if not name or not version or not text:
            raise FactsError(f"sources[{index}] needs name, version and text")
        kind = str(item.get("kind", "internal")).strip()
        if kind not in {"official", "internal", "media", "vendor"}:
            raise FactsError(f"sources[{index}].kind is not supported")
        sources.append({"id": source_id, "name": name, "version": version,
                        "kind": kind, "text": text})
    return sources


def _numbers_in(text: str) -> list[float]:
    values: list[float] = []
    for token in NUMBER.findall(text):
        values.append(float(token.rstrip("%")))
    return values


def build_facts(case: dict[str, Any]) -> dict[str, Any]:
    facts_in = case.get("facts")
    if not isinstance(facts_in, dict):
        raise FactsError("facts must be an object")
    article = facts_in.get("article")
    if not isinstance(article, dict):
        raise FactsError("facts.article must be an object")
    title = str(article.get("title", "")).strip()
    draft = str(article.get("draft", ""))
    if not title or len(normalize(draft)) < 120:
        raise FactsError("facts.article needs a title and a draft of 120+ characters")

    style = _check_style(facts_in.get("style", {}))
    constraints = _check_constraints(facts_in.get("constraints", {}))
    sources = _check_sources(case.get("sources"))

    blocks = parse_blocks(draft)
    if len(blocks) < 6:
        raise FactsError("draft must split into at least 6 blocks")
    claims = extract_claims(blocks)
    fields = {"title": title, "draft": draft}
    terms = extract_terms(fields, constraints["banned_terms"])

    source_text = "\n".join(source["text"] for source in sources)
    verifiable = 0
    for claim in claims:
        if any(number_tokens(source["text"]) >= set(claim["numbers"]) for source in sources):
            claim["verifiable"] = True
            verifiable += 1
        else:
            claim["verifiable"] = False

    words = word_count(draft)
    if words > constraints["max_words"]:
        raise FactsError(
            f"draft has {words} words, above the {constraints['max_words']} limit"
        )
    counts = {
        "blocks": len(blocks),
        "headings": sum(block["kind"] == spec.BLOCK_HEADING for block in blocks),
        "paragraphs": sum(block["kind"] == spec.BLOCK_PARAGRAPH for block in blocks),
        "quotes": sum(block["kind"] == spec.BLOCK_QUOTE for block in blocks),
        "list_blocks": sum(block["kind"] == spec.BLOCK_LIST for block in blocks),
        "list_items": sum(len(block["items"]) for block in blocks),
        "figures": sum(block["kind"] == spec.BLOCK_FIGURE for block in blocks),
        "claims": len(claims),
        "verifiable": verifiable,
        "terms": len(terms),
        "term_hits": sum(item["count"] for item in terms),
        "sources": len(sources),
        "chars": len(normalize(draft)),
        "words": words,
    }
    anchors = {
        "word_text": f"全文 {words} 字",
        "block_text": f"原文 {counts['blocks']} 个结构块",
        "claim_text": f"核对 {counts['claims']} 条数字表述",
        "term_text": f"敏感词命中 {counts['term_hits']} 处",
        "source_text": f"引用 {counts['sources']} 份来源",
    }
    allowed = _numbers_in(draft) + _numbers_in(source_text)
    for value in counts.values():
        allowed.append(float(value))
    allowed.extend([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0])
    return {
        "case_id": str(case.get("case_id", "")).strip(),
        "synthetic": bool(facts_in.get("synthetic", False)),
        "account": {
            "name": str(facts_in.get("account", {}).get("name", "")).strip(),
            "owner": str(facts_in.get("account", {}).get("owner", "")).strip(),
            "position": str(facts_in.get("account", {}).get("position", "")).strip(),
        },
        "article": {
            "title": title,
            "digest": str(article.get("digest", "")).strip(),
            "author": str(article.get("author", "")).strip(),
        },
        "style": style,
        "constraints": constraints,
        "policy": {
            "version": spec.POLICY_VERSION,
            "as_of": str(facts_in.get("as_of", "")).strip(),
            "draft_sha256": hashlib.sha256(draft.encode("utf-8")).hexdigest(),
        },
        "draft_text": draft,
        "blocks": blocks,
        "claims": claims,
        "terms": terms,
        "sources": sources,
        "counts": counts,
        "anchors": anchors,
        "allowed_numbers": sorted(set(allowed)),
        "trace_text": draft + "\n" + source_text,
        "source_text": source_text,
        "sample_path": str(Path("examples/wechat-layout-case.json")),
    }


__all__ = [
    "FactsError",
    "build_facts",
    "extract_claims",
    "extract_terms",
    "normalize",
    "parse_blocks",
    "word_count",
]
