from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    from huggingface_hub import HfApi
except Exception:  # pragma: no cover
    HfApi = None  # type: ignore

SCHEMA_VERSION = 1

def _utcnow() -> datetime:
    return datetime.now(timezone.utc)

def _month_key(dt: datetime) -> str:
    return dt.strftime("%Y-%m")

def load_events(data_dir: Path) -> Dict[str, Any]:
    p = data_dir / "events.json"
    if not p.exists():
        return {"schema_version": SCHEMA_VERSION, "events": [], "tracked_orgs": []}
    return json.loads(p.read_text(encoding="utf-8"))

def save_events(data_dir: Path, payload: Dict[str, Any]) -> None:
    p = data_dir / "events.json"
    p.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

def query_events(
    events: List[Dict[str, Any]],
    q: Optional[str] = None,
    category: Optional[str] = None,
    org: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> List[Dict[str, Any]]:
    def matches(e: Dict[str, Any]) -> bool:
        if category and category != "all":
            if e.get("category") != category:
                return False
        if org:
            if (e.get("org") or "").lower() != org.lower():
                return False
        if date_from and (e.get("date") or "") < date_from:
            return False
        if date_to and (e.get("date") or "") > date_to:
            return False
        if q:
            hay = " ".join(
                [
                    str(e.get("title", "")),
                    str(e.get("description", "")),
                    str(e.get("org", "")),
                    str(e.get("model_id", "")),
                ]
            ).lower()
            if q.lower() not in hay:
                return False
        return True

    # Sort newest-first by date, then title
    out = [e for e in events if matches(e)]
    out.sort(key=lambda x: (x.get("date", ""), x.get("title", "")), reverse=True)
    return out

def ensure_monthly_refresh(data_dir: Path) -> None:
    payload = load_events(data_dir)
    now = _utcnow()
    current_month = _month_key(now)
    last_month = payload.get("last_refresh_month")

    if last_month == current_month:
        return

    # First request in a new month triggers refresh.
    refreshed = refresh_hf_open_weights(payload)
    refreshed["last_refresh_month"] = current_month
    refreshed["last_refresh_at"] = now.isoformat()
    save_events(data_dir, refreshed)

def refresh_hf_open_weights(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Pull new/updated open-weight model releases from Hugging Face Hub and merge into events.
    This runs at most once per month (lazy-triggered), unless you delete last_refresh_month.
    """
    if HfApi is None:
        # huggingface_hub not installed in runtime image
        return payload

    hf = HfApi(token=os.getenv("HF_TOKEN"))  # token optional; unauthenticated is fine for public data

    tracked_orgs = payload.get("tracked_orgs", [])
    if not tracked_orgs:
        return payload

    # We use lastModified as a proxy for "release activity" because it is consistently available
    # via list_models(sort="lastModified", direction=-1, full=True).
    # See huggingface_hub docs for list_models parameters.
    new_events: List[Dict[str, Any]] = []
    for org in tracked_orgs:
        try:
            models = hf.list_models(author=org, sort="lastModified", direction=-1, limit=150, full=True)
        except TypeError:
            # Older versions use different signature; fall back to minimal params.
            models = hf.list_models(author=org)

        for m in models:
            # ModelInfo has "modelId"/"id" and "lastModified" depending on version.
            model_id = getattr(m, "modelId", None) or getattr(m, "id", None) or ""
            last_modified = getattr(m, "lastModified", None) or getattr(m, "last_modified", None)
            if not model_id or not last_modified:
                continue

            # Normalize to ISO date (YYYY-MM-DD)
            if isinstance(last_modified, str):
                try:
                    dt = datetime.fromisoformat(last_modified.replace("Z", "+00:00"))
                except Exception:
                    continue
            else:
                dt = last_modified

            date_iso = dt.date().isoformat()
            title = model_id.split("/")[-1]
            url = f"https://huggingface.co/{model_id}"

            new_events.append(
                {
                    "date": date_iso,
                    "month": dt.strftime("%B %Y"),
                    "title": title,
                    "description": f"{model_id} updated on Hugging Face Hub.",
                    "link": url,
                    "category": "open-weights",
                    "source": "hf:hub",
                    "org": org,
                    "model_id": model_id,
                }
            )

    # Merge (de-dup by model_id + date)
    existing = payload.get("events", [])
    seen = {(e.get("model_id"), e.get("date")) for e in existing if e.get("source") == "hf:hub"}
    for e in new_events:
        key = (e.get("model_id"), e.get("date"))
        if key not in seen:
            existing.append(e)
            seen.add(key)

    payload["events"] = existing
    return payload
