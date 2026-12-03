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
        }


def extract_records(payload: Any) -> tuple[list[dict], int | None]:
    """Return (records, total) from a response body of unknown shape."""
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)], None
    if not isinstance(payload, dict):
        return [], None
    total = payload.get("total") or payload.get("totalCount") or payload.get("count")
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
          extra: dict | None = None) -> tuple[list[dict], FetchReport]:
    rep = FetchReport(key=source.key, endpoint=source.endpoint)
    if not source.configured:
        rep.error = "not configured"
        return [], rep
    own = client is None
    client = client or httpx.Client(timeout=settings.timeout_s, follow_redirects=True)
    t0 = time.monotonic()
    rows: list[dict] = []
    try:
        page = 1
        paginated = None
        while page <= settings.max_pages:
            params = dict(source.params)
            params.update(extra or {})
            if paginated is not False:
                params.setdefault("page", page)
                params.setdefault("pageSize", settings.page_size)
            r = client.get(source.endpoint, params=params, headers=_auth_header(source.token))
            r.raise_for_status()
            body = r.json()
            recs, total = extract_records(body)
            rep.pages += 1
            if page == 1:
                rep.sample = recs[:3]
                rep.total = total
                paginated = isinstance(body, dict) and ("page" in body or total is not None)
            rows.extend(recs)
            if not paginated or not recs:
                break
            if total is not None and len(rows) >= total:
                break
            if len(recs) < int(params.get("pageSize", settings.page_size)):
                break
            page += 1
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
