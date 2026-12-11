"""Runtime model client tests."""
from __future__ import annotations

import json
from typing import Any

import pytest

from tests.fixture_model import StubModel, build_output, envelope
from wechat_layout.domain import spec
from wechat_layout.domain.model import (
    ModelConfig,
    ModelConfigError,
    ModelHTTPError,
    ModelOutputError,
    build_messages,
    generate,
    parse_envelope,
    parse_output,
)


def test_messages_carry_facts_and_schema(facts: dict[str, Any]) -> None:
    messages = build_messages(facts)
    assert messages[0]["role"] == "system"
    payload = json.loads(messages[1]["content"].split("\n", 1)[1])
    assert len(payload["blocks"]) == 12
    assert len(payload["claims"]) == 8
    assert len(payload["sources"]) == 4
    assert payload["anchors"]["claim_text"] == "核对 8 条数字表述"
    assert set(payload["output_schema"]) == set(spec.OUTPUT_KEYS)


def test_parse_output_accepts_fenced_json(facts: dict[str, Any]) -> None:
    content = "```json\n" + json.dumps(build_output(facts), ensure_ascii=False) + "\n```"
    parsed = parse_output(content)
    assert len(parsed["layout"]) == 7


def test_parse_output_rejects_missing_keys(facts: dict[str, Any]) -> None:
    output = build_output(facts)
    output.pop("risks")
    with pytest.raises(ModelOutputError) as excinfo:
        parse_output(json.dumps(output, ensure_ascii=False))
    assert "risks" in str(excinfo.value)


def test_parse_output_rejects_non_object() -> None:
    with pytest.raises(ModelOutputError):
        parse_output("[1, 2, 3]")


def test_parse_envelope_requires_content() -> None:
    with pytest.raises(ModelOutputError):
        parse_envelope({"choices": []})


def test_config_requires_all_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "WECHAT_LAYOUT_MODEL_BASE_URL",
        "WECHAT_LAYOUT_MODEL_API_KEY",
        "WECHAT_LAYOUT_MODEL_NAME",
    ):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ModelConfigError):
        ModelConfig.from_env()


def test_config_reads_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WECHAT_LAYOUT_MODEL_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("WECHAT_LAYOUT_MODEL_API_KEY", "synthetic-key")
    monkeypatch.setenv("WECHAT_LAYOUT_MODEL_NAME", "synthetic-model")
    monkeypatch.setenv("WECHAT_LAYOUT_MODEL_TIMEOUT", "3")
    config = ModelConfig.from_env()
    assert config.model == "synthetic-model"
    assert config.timeout == 3.0


def test_generate_uses_one_request(facts: dict[str, Any]) -> None:
    output = build_output(facts)
    with StubModel(output) as model:
        config = ModelConfig(base_url=model.base_url, api_key="k", model="m", timeout=5)
        parsed, requests = generate(config, facts)
    assert requests == 1
    assert parsed["title"]["text"] == output["title"]["text"]


def test_transport_maps_unreachable_endpoint(facts: dict[str, Any]) -> None:
    config = ModelConfig(base_url="http://127.0.0.1:1/v1", api_key="k", model="m", timeout=2)
    with pytest.raises(ModelHTTPError):
        generate(config, facts)


def test_envelope_shape() -> None:
    body = envelope({"ok": True})
    assert body["choices"][0]["message"]["role"] == "assistant"
    assert json.loads(body["choices"][0]["message"]["content"]) == {"ok": True}
