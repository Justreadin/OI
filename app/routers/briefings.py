"""Candidate Briefing API."""
from fastapi import APIRouter, Depends, HTTPException, Query
from app.core.firebase import Principal
from app.routers.auth import get_active_principal, get_db
from app.services.persistence.firestore_candidate_domains import CandidateDomainStore
from app.services.briefing.briefing import build_briefing

router = APIRouter(prefix="/api/briefings", tags=["Briefings"])

@router.get("")
def get_briefing(
    horizon_days: int = Query(30, ge=1, le=90),
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    try:
        return build_briefing(CandidateDomainStore(db, user.uid), horizon_days=horizon_days)
    except Exception as exc:
        raise HTTPException(503, "Briefing data is temporarily unavailable") from exc

@router.get("/summary")
def get_briefing_summary(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    data = build_briefing(CandidateDomainStore(db, user.uid), horizon_days=30)
    return {"generated_at":data["generated_at"],"summary":data["summary"]}
