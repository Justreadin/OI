
# app/routers/market.py
"""Vardinal market intelligence: global view, snapshot capture, and history."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.routers.auth import get_active_principal, get_db
from app.services.persistence.firestore_shared import SharedOpportunityStore
from app.services.intelligence.global_market import aggregate_market
from app.services.intelligence.intelligence_engine import market_snapshot


router = APIRouter(tags=["market"])


@router.get("/api/intelligence/market")
def global_market_intelligence(
    principal=Depends(get_active_principal),
    db=Depends(get_db),
):
    rows = SharedOpportunityStore(db).list_opportunities(limit=200)
    return aggregate_market(rows)


@router.post("/api/intelligence/market/snapshot")
def capture_market_snapshot(
    principal=Depends(get_active_principal),
    db=Depends(get_db),
):
    now = datetime.now(timezone.utc)
    key = now.strftime("%Y-%m-%d")

    ref = db.collection("market_intelligence_snapshots").document(key)
    existing = ref.get()

    if existing.exists:
        return {**(existing.to_dict() or {}), "already_captured_today": True}

    rows = SharedOpportunityStore(db).list_opportunities(limit=200)
    payload = market_snapshot(rows, now)
    payload["snapshot_id"] = key

    try:
        ref.create(payload)
    except Exception:
        latest = ref.get()
        return {**(latest.to_dict() or {}), "already_captured_today": True}

    return {**payload, "already_captured_today": False}


@router.get("/api/intelligence/market/history")
def market_snapshot_history(
    limit: int = 30,
    principal=Depends(get_active_principal),
    db=Depends(get_db),
):
    if not 1 <= limit <= 90:
        raise HTTPException(422, "limit must be between 1 and 90")

    rows = (
        db.collection("market_intelligence_snapshots")
        .order_by("snapshot_at", direction="DESCENDING")
        .limit(limit)
        .stream()
    )

    return {
        "snapshots": [{"id": x.id, **(x.to_dict() or {})} for x in rows],
        "interpretation": (
            "Historical indexed-sample snapshots. Compare like-for-like periods "
            "and account for source coverage and crawl cadence."
        ),
    }
