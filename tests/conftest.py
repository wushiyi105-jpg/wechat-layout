"""Shared fixtures for wechat_layout tests."""
from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests import fixture_model
from wechat_layout.domain.facts import build_facts
from wechat_layout.domain.model import ModelConfig
from wechat_layout.domain.store import SheetStore

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "examples" / "wechat-layout-case.json"


@pytest.fixture(scope="session")
def sample_case() -> dict[str, Any]:
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def case(sample_case: dict[str, Any]) -> dict[str, Any]:
    """Function-scoped copy so negative tests cannot pollute later cases."""
    return copy.deepcopy(sample_case)


@pytest.fixture
def facts(sample_case: dict[str, Any]) -> dict[str, Any]:
    return build_facts(copy.deepcopy(sample_case))


@pytest.fixture
def served(facts: dict[str, Any]) -> Iterator[fixture_model.StubModel]:
    with fixture_model.StubModel(fixture_model.build_output(facts)) as stub:
        yield stub


@pytest.fixture
def config(served: fixture_model.StubModel) -> ModelConfig:
    return ModelConfig(
        base_url=served.base_url,
        api_key="synthetic-key",
        model="synthetic-model",
        timeout=10.0,
    )


@pytest.fixture
def store(tmp_path: Path) -> Iterator[SheetStore]:
    sheet_store = SheetStore(tmp_path / "sheets.sqlite3")
    yield sheet_store
    sheet_store.close()


@pytest.fixture
def model_env(
    served: fixture_model.StubModel, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[fixture_model.StubModel]:
    monkeypatch.setenv("WECHAT_LAYOUT_DB", str(tmp_path / "settings.sqlite3"))
    monkeypatch.setenv("WECHAT_LAYOUT_MODEL_BASE_URL", served.base_url)
    monkeypatch.setenv("WECHAT_LAYOUT_MODEL_API_KEY", "synthetic-key")
    monkeypatch.setenv("WECHAT_LAYOUT_MODEL_NAME", "synthetic-model")
    monkeypatch.setenv("WECHAT_LAYOUT_MODEL_TIMEOUT", "10")
    for name in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "LLM_TIMEOUT_SECONDS"):
        monkeypatch.setenv(name, "")
    monkeypatch.delenv("WECHAT_LAYOUT_SYNTHETIC_EVIDENCE", raising=False)
    monkeypatch.delenv("WECHAT_LAYOUT_AGENT_EVIDENCE", raising=False)
    yield served
