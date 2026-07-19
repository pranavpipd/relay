"""GET /api/saved-analyses — list pre-baked analyses to load instantly.

Lets the demo presenter skip the ~12s Identify + ~45s Extract wait by clicking
into a previously-processed meeting. The card appears on the Dashboard
under "Recently processed". Clicking → fetch the full payload → jump to
the Wizard with the saved ProcessResponse + EntityMap already loaded.

Storage: flat JSON files in `data/saved_analyses/`. One file per analysis.
File name (sans extension) is the analysis id. No DB; demo-grade.

Response shapes mirror the schema the frontend already understands —
EntityMap + ProcessResponse — so the Wizard receives exactly what a live
run would have produced.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter()

# data/saved_analyses lives at <repo>/data/saved_analyses
_SAVED_DIR = Path(__file__).resolve().parents[3] / "data" / "saved_analyses"


class SavedAnalysisSummary(BaseModel):
    """Lightweight listing item shown on the Dashboard card.

    The three count fields are derived from the payload at list time so the
    card can telegraph the *shape* of each saved run (how many action items,
    how many flagged HIGH, how many Salesforce writes) without the frontend
    having to fetch the full payload just to render a preview.
    """

    id: str
    title: str
    subtitle: str | None = None
    processed_at: str | None = None
    duration_minutes: int | None = None
    action_item_count: int = 0
    high_count: int = 0
    write_count: int = 0


class SavedAnalysesListResponse(BaseModel):
    analyses: list[SavedAnalysisSummary]


@router.get("/api/saved-analyses", response_model=SavedAnalysesListResponse)
def list_saved_analyses() -> SavedAnalysesListResponse:
    """Enumerate the saved-analysis JSON files. Sorted newest first by
    processed_at (string ISO compare works for the demo)."""
    if not _SAVED_DIR.is_dir():
        return SavedAnalysesListResponse(analyses=[])

    items: list[SavedAnalysisSummary] = []
    for f in sorted(_SAVED_DIR.glob("*.json")):
        try:
            data = json.loads(f.read_text())
        except Exception:
            # Skip malformed files; don't fail the whole listing.
            continue
        pr = data.get("process_response") or {}
        action_items = pr.get("action_items") or []
        writes = pr.get("salesforce_writes") or []
        high_count = sum(
            1 for a in action_items if (a or {}).get("significance") == "high"
        )
        items.append(
            SavedAnalysisSummary(
                id=str(data.get("id") or f.stem),
                title=str(data.get("title") or f.stem),
                subtitle=data.get("subtitle"),
                processed_at=data.get("processed_at"),
                duration_minutes=data.get("duration_minutes"),
                action_item_count=len(action_items),
                high_count=high_count,
                write_count=len(writes),
            )
        )
    items.sort(key=lambda x: x.processed_at or "", reverse=True)
    return SavedAnalysesListResponse(analyses=items)


@router.get("/api/saved-analyses/{analysis_id}")
def load_saved_analysis(analysis_id: str) -> dict[str, Any]:
    """Return the full saved payload: process_response + entity_map + the
    reasoning trace. Frontend hands this to the same code path a live run
    would feed."""
    # Defend against path traversal — only allow plain ids.
    if "/" in analysis_id or ".." in analysis_id:
        raise HTTPException(status_code=400, detail="Invalid id.")

    # Resolve by the payload's own `id` field, NOT by assuming the filename
    # equals the id. Files are named with underscores
    # (dunder_mifflin_freight_rfp.json) while their `id` uses hyphens
    # (dunder-mifflin-freight-rfp), so a naive `{id}.json` lookup 404s.
    # Fast path first (covers files whose stem does match the id), then scan.
    direct = _SAVED_DIR / f"{analysis_id}.json"
    candidates = [direct] if direct.is_file() else sorted(_SAVED_DIR.glob("*.json"))
    for f in candidates:
        try:
            data = json.loads(f.read_text())
        except Exception:
            continue
        if str(data.get("id") or f.stem) == analysis_id:
            return data
    raise HTTPException(status_code=404, detail="Saved analysis not found.")
