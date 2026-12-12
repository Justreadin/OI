"""Standalone Application Intelligence endpoints."""
from fastapi import APIRouter, Depends
from app.core.firebase import Principal
from app.models.application_intelligence import ApplicationPlanRequest
from app.routers.auth import get_active_principal,get_db
from app.services.application.intelligence import build_application_plan
from app.services.persistence.firestore_candidate_domains import CandidateDomainStore

router=APIRouter(prefix="/api/application-intelligence",tags=["Application Intelligence"])

@router.post("/plan")
def create_standalone_plan(payload:ApplicationPlanRequest,user:Principal=Depends(get_active_principal),db=Depends(get_db)):
    plan=build_application_plan(
        payload.opportunity,payload.instructions,[x.model_dump() for x in payload.destinations],
        payload.selected_destination_url,payload.form_inspected,payload.screening_questions_discovered)
    work=CandidateDomainStore(db,user.uid).create("work_items",{
        "kind":"application_preparation",
        "title":(payload.opportunity.get("title") or "Opportunity application plan")[:240],
        "source_url":payload.opportunity.get("original_listing_url") or payload.opportunity.get("url"),
        "input_text":payload.instructions,
        "context":{"opportunity":payload.opportunity,"application_plan":plan},
        "application_id":None,"status":"open",
    })
    return {"work_item":work,"plan":plan}

@router.post("/resolve-destination")
def resolve_application_destination(payload:ApplicationPlanRequest,user:Principal=Depends(get_active_principal)):
    from app.services.application.intelligence import resolve_destinations
    return resolve_destinations([x.model_dump() for x in payload.destinations],payload.selected_destination_url)
