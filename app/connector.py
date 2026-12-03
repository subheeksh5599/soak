"""Reads pilot data through the consumer Connector's data endpoints.

Each dataset has its own endpoint and access token (Local Catalog -> My Acquired Assets ->
Request Access -> Use Saved Agreement -> Fetch Data). Responses are either a plain list or a
paginated object with page/pageSize/total/items. Nothing is written to disk.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from .config import Settings, Source

LIST_KEYS = ("items", "data", "results", "records", "rows", "content")


@dataclass
class FetchReport:
    key: str
    endpoint: str = ""
    ok: bool = False
    rows: int = 0
    pages: int = 0
    total: int | None = None
    seconds: float = 0.0
    error: str = ""
    sample: list[dict] = field(default_factory=list)
    truncated: bool = False
    meta: dict = field(default_factory=dict)

    def public(self) -> dict:
        return {
            "dataset": self.key,
            "endpoint": self.endpoint,
            "ok": self.ok,
            "rows": self.rows,
            "pages": self.pages,
            "total_reported": self.total,
            "seconds": round(self.seconds, 2),
            "error": self.error,
            "truncated": self.truncated,
            "sample": self.sample[:3],
            "meta": self.meta,
        }


def extract_records(payload: Any) -> tuple[list[dict], int | None]:
    """Return (records, total) from a response body of unknown shape."""
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)], None
    if not isinstance(payload, dict):
        return [], None
    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    total = payload.get("total") or payload.get("totalCount") or payload.get("count") or meta.get("total")
    total = int(total) if isinstance(total, (int, float)) else None
    for k in LIST_KEYS:
        v = payload.get(k)
        if isinstance(v, list):
            return [r for r in v if isinstance(r, dict)], total
    for v in payload.values():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            return v, total
    return [payload], total


def _auth_header(token: str) -> dict:
    return {"Authorization": token, "Accept": "application/json"}


def fetch(source: Source, settings: Settings, client: httpx.Client | None = None,
          extra: dict | None = None, on_meta=None) -> tuple[list[dict], FetchReport]:
    rep = FetchReport(key=source.key, endpoint=source.endpoint)
    if not source.configured:
        rep.error = "not configured"
        return [], rep
    own = client is None
    client = client or httpx.Client(timeout=settings.timeout_s, follow_redirects=True)
    t0 = time.monotonic()
    rows: list[dict] = []
    try:
        page, offset = 1, 0
        while page <= settings.max_pages:
            params = dict(source.params)
            params.update(extra or {})
            # The Greek pilot APIs page with limit/offset and reject unknown parameters
            # (SOAK_PAGING=page switches to page/pageSize for other providers).
            if settings.paging == "page":
                params["page"], params.setdefault("pageSize", settings.page_size)
                params["page"] = page
            else:
                params.setdefault("limit", settings.page_size)
                params["offset"] = offset
            r = client.get(source.endpoint, params=params, headers=_auth_header(source.token))
            r.raise_for_status()
            body = r.json()
            recs, total = extract_records(body)
            rep.pages += 1
            if on_meta is not None and isinstance(body, dict) and isinstance(body.get("meta"), dict):
                on_meta(body["meta"])  # full meta incl. lists (e.g. per-field sources/prefecture)
            if page == 1:
                rep.sample = recs[:3]
                rep.total = total
                if isinstance(body, dict) and isinstance(body.get("meta"), dict):
                    rep.meta = {k: v for k, v in body["meta"].items() if not isinstance(v, list)}
            rows.extend(recs)
            if not recs or total is None or len(rows) >= total:
                break
            page += 1
            offset += len(recs)
        else:
            rep.truncated = True
        rep.ok = True
    except httpx.HTTPStatusError as e:
        rep.error = f"HTTP {e.response.status_code}: {e.response.text[:200]}"
    except (httpx.HTTPError, ValueError) as e:
        rep.error = f"{type(e).__name__}: {str(e)[:200]}"
    finally:
        rep.seconds = time.monotonic() - t0
        rep.rows = len(rows)
        if own:
            client.close()
    return rows, rep
