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
    paging: str
    max_pages: int
    timeout_s: float
    # verdict thresholds, shown on screen
    rise_points: float
    rain_mm: float
    window_after_h: float
    window_before_h: float
    stuck_hours: float
    # Watermark tension thresholds (cbar, lower = wetter)
    wet_cbar: float
    dry_cbar: float
    drop_cbar: float
    drop_frac: float
    max_cbar: float
    at_limit_count: int
    # language model (optional; templates are used when absent)
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    llm_fallback_models: list
    llm_fallback_api_key: str
    llm_fallback_base_url: str
    llm_fallback_key_models: list
    llm3_base_url: str
    llm3_api_key: str
    llm3_models: list
    default_lang: str
    sensor_years: tuple[int, int]
    season_from: str
    season_to: str
    rain_daily_mean: bool
    hourly_refine: bool
    refine_workers: int
    # public rain (Open-Meteo archive at the prefecture capital) when a field has no gauge reading
    public_rain: bool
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


# The Greek sensor API returns the last 7 days unless given a range; Soak asks for daily means
# of soil water tension and rain, one season per request, for all fields at once.
DEFAULT_PARAMS = {"sensors": {"interval": "1d", "measurements": "WATERMARK,RAINMM", "limit": 5000}}


def _source(key: str) -> Source:
    up = key.upper()
    return Source(
        key=key,
        endpoint=_env(f"SOAK_{up}_ENDPOINT"),
        token=_env(f"SOAK_{up}_TOKEN"),
        params=_params(f"SOAK_{up}_PARAMS") or DEFAULT_PARAMS.get(key, {}),
    )


def _years(v: str) -> tuple[int, int]:
    try:
        a, _, b = v.partition("-")
        return int(a), int(b or a)
    except ValueError:
        return 2020, 2025


def load() -> Settings:
    return Settings(
        irrigation=_source("irrigation"),
        sensors=_source("sensors"),
        yields=_source("yields"),
        weather=_source("weather"),
        page_size=_int("SOAK_PAGE_SIZE", 1000),
        paging=_env("SOAK_PAGING", "offset"),
        max_pages=_int("SOAK_MAX_PAGES", 400),
        timeout_s=_float("SOAK_TIMEOUT_S", 60.0),
        rise_points=_float("SOAK_RISE_POINTS", 2.0),
        rain_mm=_float("SOAK_RAIN_MM", 5.0),
        window_after_h=_float("SOAK_WINDOW_AFTER_H", 48.0),
        window_before_h=_float("SOAK_WINDOW_BEFORE_H", 24.0),
        stuck_hours=_float("SOAK_STUCK_HOURS", 12.0),
        wet_cbar=_float("SOAK_WET_CBAR", 10.0),
        dry_cbar=_float("SOAK_DRY_CBAR", 30.0),
        drop_cbar=_float("SOAK_DROP_CBAR", 3.0),
        drop_frac=_float("SOAK_DROP_FRAC", 0.2),
        max_cbar=_float("SOAK_MAX_CBAR", 199.0),
        at_limit_count=_int("SOAK_AT_LIMIT_COUNT", 7),
        llm_base_url=_env("LLM_BASE_URL"),
        llm_api_key=_env("LLM_API_KEY"),
        llm_model=_env("LLM_MODEL"),
        llm_fallback_models=[x.strip() for x in _env("LLM_FALLBACK_MODELS").split(",") if x.strip()],
        llm_fallback_api_key=_env("LLM_FALLBACK_API_KEY"),
        llm_fallback_base_url=_env("LLM_FALLBACK_BASE_URL"),
        llm_fallback_key_models=[x.strip() for x in _env("LLM_FALLBACK_KEY_MODELS").split(",") if x.strip()],
        llm3_base_url=_env("LLM3_BASE_URL"),
        llm3_api_key=_env("LLM3_API_KEY"),
        llm3_models=[x.strip() for x in _env("LLM3_MODELS").split(",") if x.strip()],
        default_lang=_env("SOAK_LANG", "el"),
        field_map=_params("SOAK_FIELD_MAP"),
        sensor_years=_years(_env("SOAK_SENSOR_YEARS", "2020-2025")),
        season_from=_env("SOAK_SEASON_FROM", "03-15"),
        season_to=_env("SOAK_SEASON_TO", "11-01"),
        rain_daily_mean=_env("SOAK_RAIN_DAILY_MEAN", "1") == "1",
        hourly_refine=_env("SOAK_HOURLY_REFINE", "1") == "1",
        refine_workers=_int("SOAK_REFINE_WORKERS", 12),
        public_rain=_env("SOAK_PUBLIC_RAIN", "1").lower() not in ("0", "false", "no", "off"),
    )
