"""Per-call runtime model settings for wechat_layout.

Resolution order is intentionally field-by-field: a non-empty generic ``LLM_*``
value wins, then a non-empty ``WECHAT_LAYOUT_MODEL_*`` value, then SQLite.  No
startup snapshot is used: every base call, Agent call, Web request, CLI run and
settings probe asks :func:`effective_config` again.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

from wechat_layout.domain.model import ModelConfig, ModelConfigError

ENV_BASE_URL = "LLM_BASE_URL"
ENV_MODEL = "LLM_MODEL"
ENV_API_KEY = "LLM_API_KEY"
ENV_TIMEOUT = "LLM_TIMEOUT_SECONDS"
FALLBACK_BASE_URL = "WECHAT_LAYOUT_MODEL_BASE_URL"
FALLBACK_MODEL = "WECHAT_LAYOUT_MODEL_NAME"
FALLBACK_API_KEY = "WECHAT_LAYOUT_MODEL_API_KEY"
FALLBACK_TIMEOUT = "WECHAT_LAYOUT_MODEL_TIMEOUT"

_FIELDS = ("base_url", "model", "api_key", "timeout")
_ENV_NAMES = {
    "base_url": (ENV_BASE_URL, FALLBACK_BASE_URL),
    "model": (ENV_MODEL, FALLBACK_MODEL),
    "api_key": (ENV_API_KEY, FALLBACK_API_KEY),
    "timeout": (ENV_TIMEOUT, FALLBACK_TIMEOUT),
}
_DEFAULTS = {
    "base_url": "",
    "model": "",
    "api_key": "",
    "timeout": "60",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS layout_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    base_url TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    api_key TEXT NOT NULL DEFAULT '',
    timeout TEXT NOT NULL DEFAULT '60',
    updated_at TEXT NOT NULL DEFAULT ''
)
"""


def _settings_path() -> Path:
    from wechat_layout.domain.store import db_path

    return db_path()


def _mask(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 6:
        return "*" * len(secret)
    return secret[:2] + "***" + secret[-2:]


def _env_value(field: str) -> tuple[str, str]:
    for name in _ENV_NAMES[field]:
        value = os.environ.get(name, "").strip()
        if value:
            return value, "environment"
    return "", ""


class SettingsStore:
    def __init__(self, db_path: Path | str | None = None) -> None:
        self.path = Path(db_path) if db_path is not None else _settings_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(SCHEMA)
        self._migrate()
        self._conn.commit()

    def _migrate(self) -> None:
        columns = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(layout_settings)").fetchall()
        }
        if "timeout" not in columns:
            self._conn.execute(
                "ALTER TABLE layout_settings ADD COLUMN timeout TEXT NOT NULL DEFAULT '60'"
            )

    def close(self) -> None:
        self._conn.close()

    def save(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout: str | float | None = None,
    ) -> None:
        existing = self._conn.execute(
            "SELECT * FROM layout_settings WHERE id = 1"
        ).fetchone()
        old_key = existing["api_key"] if existing else ""
        old_timeout = existing["timeout"] if existing else "60"
        secret = old_key if api_key is None or not api_key.strip() else api_key.strip()
        timeout_text = str(timeout).strip() if timeout not in (None, "") else old_timeout
        from datetime import datetime, timezone

        self._conn.execute(
            """
            INSERT INTO layout_settings (id, base_url, model, api_key, timeout, updated_at)
            VALUES (1, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                base_url=excluded.base_url,
                model=excluded.model,
                api_key=excluded.api_key,
                timeout=excluded.timeout,
                updated_at=excluded.updated_at
            """,
            (
                base_url.strip(),
                model.strip(),
                secret,
                timeout_text or "60",
                datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            ),
        )
        self._conn.commit()

    def saved(self) -> dict[str, str]:
        row = self._conn.execute("SELECT * FROM layout_settings WHERE id = 1").fetchone()
        if row is None:
            return dict(_DEFAULTS)
        return {
            "base_url": row["base_url"] or "",
            "model": row["model"] or "",
            "api_key": row["api_key"] or "",
            "timeout": row["timeout"] or "60",
        }

    def clear_key(self) -> None:
        exists = self._conn.execute(
            "SELECT 1 FROM layout_settings WHERE id = 1"
        ).fetchone()
        if exists:
            self._conn.execute("UPDATE layout_settings SET api_key = '' WHERE id = 1")
        else:
            self._conn.execute(
                "INSERT INTO layout_settings (id, base_url, model, api_key, timeout, updated_at) "
                "VALUES (1, '', '', '', '60', '')"
            )
        self._conn.commit()


class _LazyStore:
    """Open settings only when a field actually falls back to SQLite."""

    def __init__(self) -> None:
        self._value: SettingsStore | None = None

    def get(self) -> SettingsStore:
        if self._value is None:
            self._value = SettingsStore()
        return self._value


def _parse_timeout(value: str, default: float = 60.0) -> float:
    try:
        timeout = float(value)
    except (TypeError, ValueError):
        return default
    return timeout if timeout > 0 else default


def resolved() -> dict[str, Any]:
    lazy = _LazyStore()
    values: dict[str, Any] = {}
    for field in _FIELDS:
        env_value, source = _env_value(field)
        if env_value:
            values[field] = env_value
            values[f"{field}_source"] = source
            continue
        saved = lazy.get().saved()
        values[field] = saved[field]
        values[f"{field}_source"] = "database" if saved.get(field) else "default"
    values["timeout_value"] = _parse_timeout(str(values["timeout"]))
    return values


def effective_config() -> ModelConfig:
    values = resolved()
    missing = [
        label
        for field, label in (
            ("base_url", "LLM_BASE_URL / WECHAT_LAYOUT_MODEL_BASE_URL"),
            ("model", "LLM_MODEL / WECHAT_LAYOUT_MODEL_NAME"),
        )
        if not str(values[field]).strip()
    ]
    if missing:
        raise ModelConfigError("missing model configuration: " + ", ".join(missing))
    return ModelConfig(
        base_url=str(values["base_url"]).strip(),
        api_key=str(values["api_key"]).strip(),
        model=str(values["model"]).strip(),
        timeout=float(values["timeout_value"]),
    )


def view() -> dict[str, Any]:
    values = resolved()
    saved = _LazyStore().get().saved()
    field_sources = {field: values[f"{field}_source"] for field in _FIELDS}
    source = (
        "environment"
        if any(item == "environment" for item in field_sources.values())
        else "database"
    )
    fields = {
        "base_url": values["base_url"],
        "model": values["model"],
        "api_key_masked": _mask(str(values["api_key"])),
        "timeout": str(values["timeout_value"]),
        "sources": field_sources,
        "defaults": dict(_DEFAULTS),
    }
    return {
        "base_url": values["base_url"],
        "model": values["model"],
        "api_key_masked": _mask(str(values["api_key"])),
        "key_masked": _mask(str(values["api_key"])),
        "has_api_key": bool(str(values["api_key"]).strip()),
        "has_key": bool(str(values["api_key"]).strip()),
        "timeout": values["timeout_value"],
        "source": source,
        "saved_has_api_key": bool(saved["api_key"]),
        "env_names": {
            "base_url": list(_ENV_NAMES["base_url"]),
            "model": list(_ENV_NAMES["model"]),
            "api_key": list(_ENV_NAMES["api_key"]),
            "timeout": list(_ENV_NAMES["timeout"]),
        },
        "fields": fields,
    }


def save_settings(
    base_url: str,
    model: str,
    api_key: str | None = None,
    timeout: str | float | None = None,
) -> dict[str, Any]:
    SettingsStore().save(base_url, model, api_key, timeout)
    return view()


def clear_key() -> dict[str, Any]:
    SettingsStore().clear_key()
    return view()


def settings_view() -> dict[str, Any]:
    return view()


def probe_saved() -> dict[str, Any]:
    from wechat_layout.domain.model import probe_model

    return probe_model()


def apply_env(config: ModelConfig) -> None:
    """Compatibility no-op: settings are resolved per call, never snapshotted."""
    return None


__all__ = [
    "ENV_API_KEY",
    "ENV_BASE_URL",
    "ENV_MODEL",
    "ENV_TIMEOUT",
    "SettingsStore",
    "apply_env",
    "clear_key",
    "effective_config",
    "probe_saved",
    "resolved",
    "save_settings",
    "settings_view",
    "view",
]