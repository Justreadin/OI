"""Shared career correspondence records; Gmail transport remains in the integration layer."""
from fastapi import APIRouter, Depends, HTTPException, Query
from email.message import EmailMessage
from datetime import datetime, timezone
from app.core.firebase import Principal
from app.models.correspondence import CorrespondenceCreate, CorrespondenceUpdate, CorrespondenceSendRequest
from app.integrations.gmail_service import decrypt_token, encrypt_token, send_raw_message
from app.routers.auth import get_active_principal,get_db
from app.services.persistence.firestore_candidate_domains import CandidateDomainStore

router=APIRouter(prefix="/api/correspondence",tags=["Correspondence"])
def _repo(user,db): return CandidateDomainStore(db,user.uid)

@router.post("",status_code=201)
def create_correspondence(payload:CorrespondenceCreate,user:Principal=Depends(get_active_principal),db=Depends(get_db)):
    repo=_repo(user,db)
    if payload.application_id and not repo.get("applications",payload.application_id):
        raise HTTPException(404,"Application not found")
    record=payload.model_dump()
    record.update({"status":"draft","transport_status":"not_sent","gmail_message_id":None,"receipt_status":"unknown"})
    return repo.create("correspondence",record)

@router.get("")
def list_correspondence(application_id:str|None=None,status:str|None=None,limit:int=Query(50,ge=1,le=100),user:Principal=Depends(get_active_principal),db=Depends(get_db)):
    rows=_repo(user,db).list("correspondence",limit)
    if application_id: rows=[x for x in rows if x.get("application_id")==application_id]
    if status: rows=[x for x in rows if x.get("status")==status]
    return {"records":rows}

@router.get("/{correspondence_id}")
def get_correspondence(correspondence_id:str,user:Principal=Depends(get_active_principal),db=Depends(get_db)):
    item=_repo(user,db).get("correspondence",correspondence_id)
    if not item: raise HTTPException(404,"Correspondence record not found")
    return item

@router.patch("/{correspondence_id}")
def update_correspondence(correspondence_id:str,payload:CorrespondenceUpdate,user:Principal=Depends(get_active_principal),db=Depends(get_db)):
    changes=payload.model_dump(exclude_unset=True)
    if not changes: raise HTTPException(400,"No changes supplied")
    repo=_repo(user,db); item=repo.get("correspondence",correspondence_id)
    if not item: raise HTTPException(404,"Correspondence record not found")
    if item.get("transport_status")=="sent" and {"to","subject","body"} & set(changes):
        raise HTTPException(409,"Sent correspondence is immutable; create a new message")
    return repo.update("correspondence",correspondence_id,changes)

@router.post("/{correspondence_id}/associate/{application_id}")
def associate_correspondence(correspondence_id:str,application_id:str,user:Principal=Depends(get_active_principal),db=Depends(get_db)):
    repo=_repo(user,db)
    if not repo.get("applications",application_id): raise HTTPException(404,"Application not found")
    item=repo.get("correspondence",correspondence_id)
    if not item: raise HTTPException(404,"Correspondence record not found")
    return repo.update("correspondence",correspondence_id,{"application_id":application_id})


@router.post("/{correspondence_id}/send")
def send_correspondence(correspondence_id: str, payload: CorrespondenceSendRequest,
                       user: Principal = Depends(get_active_principal), db=Depends(get_db)):
    """Send a candidate-confirmed correspondence draft through the connected Gmail account.

    Gmail acceptance is recorded separately from employer receipt. A reserved
    idempotency key is never automatically retried after an uncertain outcome.
    """
    if not user.email_verified:
        raise HTTPException(403, "Verify your email before sending correspondence")
    if payload.confirmation != "SEND THIS CORRESPONDENCE":
        raise HTTPException(400, "Exact send confirmation phrase is required")
    repo = _repo(user, db)
    item = repo.get("correspondence", correspondence_id)
    if not item:
        raise HTTPException(404, "Correspondence record not found")
    if item.get("transport_status") == "sent" or item.get("status") == "sent":
        raise HTTPException(409, "This correspondence has already been sent")
    recipient = str(item.get("to") or "").strip()
    subject = str(item.get("subject") or "").strip()
    body = str(item.get("body") or "")
    if not recipient or "@" not in recipient or not subject or not body.strip():
        raise HTTPException(422, "A valid recipient, subject and message body are required")

    from app.services.persistence.firestore_shared import FirestoreGmailRepository
    gmail = FirestoreGmailRepository(db, user.uid)
    connection = gmail.connection()
    if not connection or connection.get("status") != "connected":
        raise HTTPException(409, "Connect Gmail before sending correspondence")
    try:
        reserved, _ = gmail.reserve_send(payload.idempotency_key, {
            "kind": "correspondence", "correspondence_id": correspondence_id,
            "to": recipient, "subject": subject,
        })
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not reserved:
        raise HTTPException(409, "This send key has already been used. Check Gmail Sent and correspondence history; uncertain sends are not retried automatically.")

    try:
        token = decrypt_token(connection["encrypted_token"])
        message = EmailMessage()
        message["To"] = recipient
        for address in item.get("cc") or []:
            if address and "@" in address:
                message["Cc"] = (str(message.get("Cc")) + ", " if message.get("Cc") else "") + address
        message["Subject"] = subject
        message.set_content(body)
        result, token = send_raw_message(token, message.as_bytes())
        gmail.save_connection(encrypt_token(token), connection["email"], connection.get("scopes", []), token.get("expires_at"))
        gmail.finish_send(payload.idempotency_key, {
            "status": "sent", "gmail_message_id": result.get("id"),
            "gmail_thread_id": result.get("threadId"), "delivery_status": "unknown",
        })
        updated = repo.update("correspondence", correspondence_id, {
            "status": "sent", "transport_status": "sent",
            "gmail_message_id": result.get("id"), "gmail_thread_id": result.get("threadId"),
            "sent_at": datetime.now(timezone.utc), "receipt_status": "unknown",
        })
        return {"correspondence": updated, "transport_status": "sent",
                "gmail_message_id": result.get("id"), "employer_receipt_confirmed": False}
    except Exception as exc:
        try:
            gmail.finish_send(payload.idempotency_key, {"status": "unknown", "error": str(exc)[:500], "delivery_status": "unknown"})
            repo.update("correspondence", correspondence_id, {"transport_status": "unknown", "receipt_status": "unknown"})
        except Exception:
            pass
        raise HTTPException(502, "Gmail send outcome is uncertain. Check Gmail Sent before attempting another send.") from exc
