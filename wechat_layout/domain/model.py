"""Runtime model client for the WeChat layout sheet."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from wechat_layout.domain import spec

SYSTEM_PROMPT = """你是公众号排版编辑助手：程序已把稿件拆成带编号的结构块、逐条抽出了
带数字的句子和敏感词，也给了来源原文。你的核心任务是：把这些块排成可直接粘贴进公众号
编辑器的 HTML，并逐条核对事实。

硬规则：
1. layout 写 4-8 个版块，字段只有 section_id、block_ids、kind、html、note。
   section_id 写 S-01 起的编号；block_ids 必须取自输入 blocks 的 block_id，全部覆盖、
   不重复、按原文顺序；kind 只能取 lead/body/quote/list/figure/callout，首节必须是 lead。
2. html 每节都以 <section 开头，并带一个 style 属性；只能用行内样式，禁止 <script>、
   <iframe>、<link>、<style>、外部图片或跳转链接，不能带 class 依赖外部 CSS。
3. 正文必须逐字保留：每个块的文字原样放进它所属版块，不许改字、删段、合并句子、
   改写数字。允许加 <strong>、<em> 这类行内标签做强调，但标签里的文字必须和原文一致。
4. note 写 12-80 字，说明这一节为什么这样排（给编辑看），不要重复正文。
5. claims 与输入 claims 一一对应：claim_id 照抄，verdict 取 supported/unverified/
   conflict，note 写 10-80 字。
   - supported：必须给出 source_ids，且被引来源原文同时出现这条表述里的全部数字。
   - unverified：source_ids 留空数组，说明还缺哪类来源。
   - conflict：必须给出 source_ids，且被引来源不含这条表述的全部数字，说明冲突在哪。
6. terms 覆盖输入 terms 的每一个词：term 照抄，action 取 replaced/removed/
   kept_quoted，note 写 6-60 字。正文里的词保留时用 kept_quoted 并说明为什么不改。
7. title 写 8 到限制字数的标题，digest 写 10 到限制字数的摘要，各带 10-60 字 reason；
   标题和摘要里不得出现任何敏感词或“稳赚不赔”这类承诺话术。
8. summary 写 180-480 字，必须原样包含输入的 word_text、block_text、claim_text、
   term_text，以及“排成 N 个版块”（N 是你实际写的版块数）。
9. checks 写 2-4 条 15-80 字，risks 写 2-3 条 20-100 字；不要写承诺、不要编造数字，
   除输入给出的数字外不要引入新数字。"""


class ModelConfigError(RuntimeError):
    """Raised when runtime model configuration is missing."""


class ModelTimeout(RuntimeError):
    """Raised when the model call times out."""


class ModelHTTPError(RuntimeError):
    """Raised when the model endpoint returns a non-2xx response."""


class ModelOutputError(RuntimeError):
    """Raised when the model output cannot be parsed as the expected envelope."""


@dataclass(frozen=True)
class ModelConfig:
    base_url: str
    api_key: str
    model: str
    timeout: float = 60.0

    @classmethod
    def from_env(cls) -> ModelConfig:
        base_url = os.environ.get("WECHAT_LAYOUT_MODEL_BASE_URL", "").strip()
        api_key = os.environ.get("WECHAT_LAYOUT_MODEL_API_KEY", "").strip()
        model = os.environ.get("WECHAT_LAYOUT_MODEL_NAME", "").strip()
        if not base_url or not api_key or not model:
            raise ModelConfigError(
                "WECHAT_LAYOUT_MODEL_BASE_URL / WECHAT_LAYOUT_MODEL_API_KEY / "
                "WECHAT_LAYOUT_MODEL_NAME must be set"
            )
        timeout = float(os.environ.get("WECHAT_LAYOUT_MODEL_TIMEOUT", "60") or 60)
        return cls(base_url=base_url, api_key=api_key, model=model, timeout=timeout)


def resolve_config() -> ModelConfig:
    """Resolve the effective per-field configuration on every business call."""
    from wechat_layout.domain.ai_settings import effective_config

    return effective_config()


class HttpTransport:
    """Single-shot JSON POST to an OpenAI-compatible chat endpoint."""

    def __init__(self, config: ModelConfig) -> None:
        self.config = config
        self.requests_made = 0

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        api_key = self.config.api_key.strip()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    def post(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        payload = json.dumps(
            {"model": self.config.model, "messages": messages, "temperature": 0.2},
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            self.config.base_url.rstrip("/") + "/chat/completions",
            data=payload,
            headers=self._headers(),
            method="POST",
        )
        self.requests_made += 1
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout) as response:
                body = response.read().decode("utf-8")
        except TimeoutError as exc:
            raise ModelTimeout("model call timed out") from exc
        except urllib.error.HTTPError as exc:
            raise ModelHTTPError(f"model endpoint returned HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise ModelHTTPError(f"model endpoint unreachable: {exc.reason}") from exc
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise ModelOutputError("model response is not JSON") from exc


def build_messages(facts: dict[str, Any]) -> list[dict[str, str]]:
    payload = {
        "case_id": facts["case_id"],
        "account": facts["account"],
        "article": facts["article"],
        "style": facts["style"],
        "constraints": {
            "max_words": facts["constraints"]["max_words"],
            "title_max_chars": facts["constraints"]["title_max_chars"],
            "digest_max_chars": facts["constraints"]["digest_max_chars"],
            "banned_terms": facts["constraints"]["banned_terms"],
            "disclaimer": facts["constraints"]["disclaimer"],
        },
        "policy": facts["policy"],
        "counts": facts["counts"],
        "anchors": facts["anchors"],
        "blocks": [
            {
                "block_id": block["block_id"],
                "kind": block["kind"],
                "label": block["label"],
                "text": block["text"],
                "chars": block["chars"],
            }
            for block in facts["blocks"]
        ],
        "claims": [
            {
                "claim_id": claim["claim_id"],
                "block_id": claim["block_id"],
                "sentence": claim["sentence"],
                "numbers": claim["numbers"],
                "verifiable": claim["verifiable"],
            }
            for claim in facts["claims"]
        ],
        "terms": facts["terms"],
        "sources": [
            {
                "id": source["id"],
                "name": source["name"],
                "version": source["version"],
                "kind": source["kind"],
                "text": source["text"],
            }
            for source in facts["sources"]
        ],
        "output_schema": {
            "summary": "string",
            "layout": [
                {
                    "section_id": "string",
                    "block_ids": ["string"],
                    "kind": "string",
                    "html": "string",
                    "note": "string",
                }
            ],
            "claims": [
                {"claim_id": "string", "verdict": "string",
                 "source_ids": ["string"], "note": "string"}
            ],
            "title": {"text": "string", "reason": "string"},
            "digest": {"text": "string", "reason": "string"},
            "terms": [{"term": "string", "action": "string", "note": "string"}],
            "checks": ["string"],
            "risks": ["string"],
        },
    }
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "下面是程序拆好的结构块、数字表述、敏感词、来源原文和限制，"
                "请只输出 JSON 对象，不要输出其他文字：\n"
                + json.dumps(payload, ensure_ascii=False, indent=2)
            ),
        },
    ]


def parse_envelope(payload: dict[str, Any]) -> str:
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ModelOutputError("response misses choices[0].message.content") from exc
    if not isinstance(content, str) or not content.strip():
        raise ModelOutputError("model content is empty")
    return content.strip()


def parse_output(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1])
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ModelOutputError("model content is not a JSON object") from exc
    if not isinstance(data, dict):
        raise ModelOutputError("model output must be a JSON object")
    missing = [key for key in spec.OUTPUT_KEYS if key not in data]
    if missing:
        raise ModelOutputError(f"model output misses keys: {missing}")
    for key in ("layout", "claims", "terms", "checks", "risks"):
        if not isinstance(data[key], list):
            raise ModelOutputError(f"{key} must be an array")
    for key in ("summary",):
        if not isinstance(data[key], str):
            raise ModelOutputError(f"{key} must be a string")
    for key in ("title", "digest"):
        if not isinstance(data[key], dict):
            raise ModelOutputError(f"{key} must be an object")
    return data


def generate(config: ModelConfig, facts: dict[str, Any]) -> tuple[dict[str, Any], int]:
    transport = HttpTransport(config)
    raw = transport.post(build_messages(facts))
    output = parse_output(parse_envelope(raw))
    return output, transport.requests_made


__all__ = [
    "HttpTransport",
    "ModelConfig",
    "ModelConfigError",
    "ModelHTTPError",
    "ModelOutputError",
    "ModelTimeout",
    "build_messages",
    "generate",
    "parse_output",
    "probe_model",
]


def probe_model() -> dict[str, Any]:
    """Send one minimal request to verify the effective runtime configuration."""
    config = resolve_config()
    transport = HttpTransport(config)
    envelope = transport.post(
        [{"role": "user", "content": '只回复 {"status":"ok"}，不要输出其他文字。'}]
    )
    content = parse_envelope(envelope)
    return {"status": "ok", "detail": content[:80], "requests": transport.requests_made}
