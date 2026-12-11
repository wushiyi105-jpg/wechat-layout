"""Shared fixtures for wechat_layout tests."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from wechat_layout.domain.facts import build_facts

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
