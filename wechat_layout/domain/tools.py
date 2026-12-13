"""Read-only evidence tools for the WeChat layout sheet."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from typing import Any

from wechat_layout.domain import spec

TOOL_VERSION = "1.0"
TOOL_STEP_LIMIT = 5


class ToolError(ValueError):
    """Unknown tool, bad arguments or unavailable object."""


class ToolNotFoundError(ToolError):
    """The requested tool is not registered."""


class ToolArgumentError(ToolError):
    """Arguments do not match the tool contract."""


def _sha(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _str(args: dict[str, Any], key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolArgumentError(f"argument {key} must be a non-empty string")
    return value.strip()


def _only(args: dict[str, Any], keys: tuple[str, ...]) -> None:
    extra = [key for key in args if key not in keys]
    if extra:
        raise ToolArgumentError(f"unexpected arguments: {sorted(extra)}")


class ToolRegistry:
    """Deterministic read-only view over the recomputed layout evidence."""

    def __init__(self, facts: dict[str, Any], source_refs: list[dict[str, Any]]) -> None:
        self.facts = facts
        self.source_refs = source_refs
        self._blocks = {row["block_id"]: row for row in facts["blocks"]}
        self._claims = {row["claim_id"]: row for row in facts["claims"]}
        self._terms = {row["term"]: row for row in facts["terms"]}
        self._sources = {row["id"]: row for row in facts["sources"]}
        self._tools: dict[str, tuple[str, Callable[[dict[str, Any]], dict[str, Any]]]] = {
            "layout_overview": (
                "总览：结构块/段落/小标题/清单/引用/图注数、数字表述数、敏感词命中、样式与限制",
                self._overview,
            ),
            "block_detail": (
                "按 B 编号读取结构块类型、原文、字数与块内数字",
                self._block,
            ),
            "claim_detail": (
                "按 C 编号读取待核数字表述、所属块、数字、来源可否支撑与命中来源",
                self._claim,
            ),
            "term_detail": (
                "按敏感词读取出现次数、出现字段与处置要求",
                self._term,
            ),
            "style_detail": ("读取主题、主色/强调色、密度、字体与标题/摘要/字数上限", self._style),
            "source_lookup": ("按 SRC 编号读取来源名称、版本、类型与原文", self._source),
            "section_candidates": (
                "按原文顺序给出可用的版块分组建议：连续块、建议 kind 与块编号",
                self._sections,
            ),
        }

    def describe(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "description": desc} for name, (desc, _) in sorted(self._tools.items())
        ]

    def call(self, name: Any, args: Any) -> dict[str, Any]:
        if not isinstance(name, str) or name not in self._tools:
            raise ToolNotFoundError(f"unknown tool: {name!r}")
        if not isinstance(args, dict):
            raise ToolArgumentError("arguments must be an object")
        _, handler = self._tools[name]
        observation = handler(args)
        return {
            "tool": name,
            "args": args,
            "observation": observation,
            "observation_sha256": _sha(observation),
        }

    def _overview(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        facts = self.facts
        return {
            "case_id": facts["case_id"],
            "account": dict(facts["account"]),
            "article": dict(facts["article"]),
            "style": dict(facts["style"]),
            "constraints": dict(facts["constraints"]),
            "counts": dict(facts["counts"]),
            "anchors": dict(facts["anchors"]),
            "block_ids": [row["block_id"] for row in facts["blocks"]],
            "claim_ids": [row["claim_id"] for row in facts["claims"]],
            "term_words": [row["term"] for row in facts["terms"]],
        }

    def _row(
        self, mapping: dict[str, dict[str, Any]], args: dict[str, Any], key: str
    ) -> dict[str, Any]:
        value = _str(args, key)
        _only(args, (key,))
        row = mapping.get(value)
        if row is None:
            raise ToolArgumentError(f"unknown {key}: {value}")
        return dict(row)

    def _block(self, args: dict[str, Any]) -> dict[str, Any]:
        row = self._row(self._blocks, args, "block_id")
        return {
            "block_id": row["block_id"],
            "index": row["index"],
            "kind": row["kind"],
            "label": row["label"],
            "text": row["text"],
            "items": list(row["items"]),
            "chars": row["chars"],
            "numbers": sorted(
                {token for token in re.findall(r"\d+(?:\.\d+)?%?", row["text"])}
            ),
        }

    def _claim(self, args: dict[str, Any]) -> dict[str, Any]:
        row = self._row(self._claims, args, "claim_id")
        hit_sources = [
            source["id"]
            for source in self.facts["sources"]
            if set(row["numbers"]) <= {
                token
                for token in re.findall(r"\d+(?:\.\d+)?%?", source["text"])
            }
        ]
        return {
            "claim_id": row["claim_id"],
            "block_id": row["block_id"],
            "sentence": row["sentence"],
            "numbers": list(row["numbers"]),
            "verifiable": row["verifiable"],
            "supporting_source_ids": hit_sources,
        }

    def _term(self, args: dict[str, Any]) -> dict[str, Any]:
        row = self._row(self._terms, args, "term")
        return {
            "term": row["term"],
            "count": row["count"],
            "fields": list(row["fields"]),
            "required_actions": ["replaced", "removed", "kept_quoted"],
        }

    def _style(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        return {
            "style": dict(self.facts["style"]),
            "constraints": dict(self.facts["constraints"]),
            "allowed_kinds": list(spec.KINDS),
        }

    def _source(self, args: dict[str, Any]) -> dict[str, Any]:
        row = self._row(self._sources, args, "source_id")
        return {
            "id": row["id"],
            "name": row["name"],
            "version": row["version"],
            "kind": row["kind"],
            "text": row["text"],
        }

    def _sections(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        from wechat_layout.domain.spec import (
            BLOCK_HEADING,
            BLOCK_PARAGRAPH,
            KIND_BODY,
            KIND_FIGURE,
            KIND_LEAD,
            KIND_LIST,
            KIND_QUOTE,
        )

        groups: list[dict[str, Any]] = []
        blocks = self.facts["blocks"]
        index = 0
        groups.append({"kind": KIND_LEAD, "block_ids": [blocks[0]["block_id"]]})
        index = 1
        while index < len(blocks):
            block = blocks[index]
            if block["kind"] == BLOCK_HEADING:
                ids = [block["block_id"]]
                index += 1
                while index < len(blocks) and blocks[index]["kind"] == BLOCK_PARAGRAPH:
                    ids.append(blocks[index]["block_id"])
                    index += 1
                groups.append({"kind": KIND_BODY, "block_ids": ids})
            elif block["kind"] == BLOCK_PARAGRAPH:
                ids = []
                while index < len(blocks) and blocks[index]["kind"] == BLOCK_PARAGRAPH:
                    ids.append(blocks[index]["block_id"])
                    index += 1
                groups.append({"kind": KIND_BODY, "block_ids": ids})
            elif block["kind"] == "quote":
                groups.append({"kind": KIND_QUOTE, "block_ids": [block["block_id"]]})
                index += 1
            elif block["kind"] == "list":
                groups.append({"kind": KIND_LIST, "block_ids": [block["block_id"]]})
                index += 1
            else:
                groups.append({"kind": KIND_FIGURE, "block_ids": [block["block_id"]]})
                index += 1
        return {"groups": groups, "count": len(groups)}

    def allowed_numbers(self) -> list[float]:
        return list(self.facts["allowed_numbers"])


__all__ = [
    "TOOL_STEP_LIMIT",
    "TOOL_VERSION",
    "ToolArgumentError",
    "ToolError",
    "ToolNotFoundError",
    "ToolRegistry",
]
