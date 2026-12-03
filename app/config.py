"""All settings come from environment variables (set in the chart's values.yaml)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


@dataclass
class Source:
    """One dataset reached through the consumer Connector (endpoint + token from the Local Catalog)."""

    key: str
    endpoint: str
    token: str
    params: dict = field(default_factory=dict)

    @property
    def configured(self) -> bool:
        return bool(self.endpoint and self.token)


@dataclass
class Settings:
    irrigation: Source
    sensors: Source
    yields: Source
    weather: Source
    page_size: int
    max_pages: int
    timeout_s: float
    # verdict thresholds, shown on screen
    rise_points: float
    rain_mm: float
    window_after_h: float
    window_before_h: float
    stuck_hours: float
    # language model (optional; templates are used when absent)
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    default_lang: str
    # optional field-name overrides, JSON: {"sensors": {"time": "ts", ...}, ...}
    field_map: dict


def _params(name: str) -> dict:
    raw = _env(name)
    if not raw:
        return {}
    try:
        val = json.loads(raw)
        return val if isinstance(val, dict) else {}
    except json.JSONDecodeError:
        return {}


def _source(key: str) -> Source:
    up = key.upper()
    return Source(
        key=key,
        endpoint=_env(f"SOAK_{up}_ENDPOINT"),
        token=_env(f"SOAK_{up}_TOKEN"),
        params=_params(f"SOAK_{up}_PARAMS"),
    )


def load() -> Settings:
    return Settings(
        irrigation=_source("irrigation"),
        sensors=_source("sensors"),
        yields=_source("yields"),
        weather=_source("weather"),
        page_size=_int("SOAK_PAGE_SIZE", 200),
        max_pages=_int("SOAK_MAX_PAGES", 400),
        timeout_s=_float("SOAK_TIMEOUT_S", 60.0),
        rise_points=_float("SOAK_RISE_POINTS", 2.0),
        rain_mm=_float("SOAK_RAIN_MM", 5.0),
        window_after_h=_float("SOAK_WINDOW_AFTER_H", 48.0),
        window_before_h=_float("SOAK_WINDOW_BEFORE_H", 24.0),
        stuck_hours=_float("SOAK_STUCK_HOURS", 12.0),
        llm_base_url=_env("LLM_BASE_URL"),
        llm_api_key=_env("LLM_API_KEY"),
        llm_model=_env("LLM_MODEL"),
        default_lang=_env("SOAK_LANG", "el"),
        field_map=_params("SOAK_FIELD_MAP"),
    )
