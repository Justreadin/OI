"""Independent candidate work items, reusable outside Application Studio."""
from __future__ import annotations
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
import json
from app.core.config import settings
from app.core.firebase import Principal
from app.models.application_intelligence import WorkItemCreate, WorkItemUpdate, WorkItemAssociation
from app.routers.auth import get_active_principal, get_db
from app.services.persistence.firestore_candidate_domains import CandidateDomainStore

router = APIRouter(prefix="/api/work-items", tags=["Work items"])

def _repo(user, db):
    return CandidateDomainStore(db, user.uid)

@router.post("", status_code=201)
def create_work_item(payload: WorkItemCreate, user: Principal = Depends(get_active_principal), db=Depends(get_db)):
    data = payload.model_dump()
    data.update({"status":"open","application_id":None,"association_history":[]})
    try:
        return _repo(user,db).create("work_items", data)
    except Exception as exc:
        raise HTTPException(409,"Unable to create work item") from exc

@router.get("")
def list_work_items(kind: str | None = None, limit: int = Query(50,ge=1,le=100), user: Principal = Depends(get_active_principal), db=Depends(get_db)):
    rows = _repo(user,db).list("work_items",limit)
    if kind:
        rows = [x for x in rows if x.get("kind")==kind]
    return {"records":rows}

@router.get("/{work_item_id}")
def get_work_item(work_item_id: str, user: Principal = Depends(get_active_principal), db=Depends(get_db)):
    item = _repo(user,db).get("work_items",work_item_id)
    if not item: raise HTTPException(404,"Work item not found")
    return item

@router.patch("/{work_item_id}")
def update_work_item(work_item_id: str, payload: WorkItemUpdate, user: Principal = Depends(get_active_principal), db=Depends(get_db)):
    changes = payload.model_dump(exclude_unset=True)
    if not changes: raise HTTPException(400,"No changes supplied")
    item = _repo(user,db).update("work_items",work_item_id,changes)
    if not item: raise HTTPException(404,"Work item not found")
    return item


@router.post("/{work_item_id}/generate-answer")
def generate_standalone_screening_answer(work_item_id: str, user: Principal = Depends(get_active_principal), db=Depends(get_db)):
    repo=_repo(user,db)
    item=repo.get("work_items",work_item_id)
    if not item or item.get("kind")!="screening_question":
        raise HTTPException(404,"Screening question not found")
    context=item.get("context") or {}
    facts=[]
    candidate_context=str(context.get("candidate_context") or "")
    for row in context.get("evidence") or []:
        if isinstance(row,dict):
            value=row.get("fact") or row.get("claim") or row.get("text")
            if value: facts.append(str(value))
    if candidate_context.strip(): facts.append(candidate_context.strip())
    if not facts:
        return {"status":"needs_candidate_input","answer":"","missing_information":["Provide a real example and your contribution."]}
    answer=" ".join(facts); ai_generated=False; missing=[]
    if settings.openai_api_key:
        try:
            from openai import OpenAI
            prompt={"question":item.get("input_text",""),"candidate_facts":facts,"word_limit":context.get("word_limit"),"format_requirement":context.get("format_requirement"),"rules":["Use only supplied facts.","Do not invent metrics, dates, employers, qualifications, responsibilities or outcomes.","If evidence is insufficient, list missing information.","Return JSON: answer, missing_information."]}
            response=OpenAI(api_key=settings.openai_api_key).chat.completions.create(model=settings.openai_model,messages=[{"role":"system","content":"You write factual job application answers and never invent candidate facts. Return valid JSON only."},{"role":"user","content":json.dumps(prompt)}],response_format={"type":"json_object"},temperature=0.2)
            data=json.loads(response.choices[0].message.content or "{}")
            answer=str(data.get("answer") or "").strip(); missing=data.get("missing_information") or []; ai_generated=bool(answer)
        except Exception:
            ai_generated=False
    if not ai_generated:
        answer=candidate_context.strip() or " ".join(facts)
        missing=["AI drafting unavailable; candidate should edit this source material into a complete answer."]
    limit=context.get("word_limit")
    if limit: answer=" ".join(answer.split()[:int(limit)])
    updated=repo.update("work_items",work_item_id,{"answer":answer,"answer_status":"draft","candidate_reviewed":False,"missing_information":missing,"ai_generated":ai_generated})
    return {"status":"draft","answer":answer,"word_count":len(answer.split()),"word_limit":limit,"missing_information":missing,"candidate_reviewed":False,"ai_generated":ai_generated}

@router.post("/{work_item_id}/associate")
def associate_work_item(work_item_id: str, payload: WorkItemAssociation, user: Principal = Depends(get_active_principal), db=Depends(get_db)):
    repo = _repo(user,db)
    work_ref = repo._col("work_items").document(work_item_id)
    app_ref = repo._col("applications").document(payload.application_id)
    stamp = datetime.now(timezone.utc)
    def operation(tx):
        work = work_ref.get(transaction=tx) if tx else work_ref.get()
        application = app_ref.get(transaction=tx) if tx else app_ref.get()
        if not work.exists or (work.to_dict() or {}).get("owner_uid") != user.uid:
            return "missing_work"
        if not application.exists or (application.to_dict() or {}).get("owner_uid") != user.uid:
            return "missing_application"
        wd = work.to_dict() or {}
        ad = application.to_dict() or {}
        history = list(wd.get("association_history") or [])
        association = {"application_id":payload.application_id,"associated_at":stamp.isoformat()}
        if not any(x.get("application_id")==payload.application_id for x in history):
            history.append(association)
        work_changes={"application_id":payload.application_id,"association_history":history,"updated_at":stamp}
        ids=list(ad.get("associated_work_item_ids") or [])
        if work_item_id not in ids: ids.append(work_item_id)
        app_changes={"associated_work_item_ids":ids,"updated_at":stamp}
        if tx:
            tx.update(work_ref,work_changes); tx.update(app_ref,app_changes)
        else:
            work_ref.update(work_changes); app_ref.update(app_changes)
        return "ok"
    result=repo._run_transaction(operation)
    if result=="missing_work": raise HTTPException(404,"Work item not found")
    if result=="missing_application": raise HTTPException(404,"Application not found")
    return repo.get("work_items",work_item_id)
