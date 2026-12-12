"""Firestore-native candidate workflows and Gmail/browser integrations.

All private records are rooted at users/{Firebase UID}.
This router does not import SQLAlchemy models.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from google.cloud import firestore

from app.core.firebase import Principal
from app.integrations.browser_assistant import (
    _profile_key,
    fill_form,
    inspect_form,
)
from app.integrations.gmail_service import (
    authorization_url,
    client_config,
    decrypt_token,
    encrypt_token,
    exchange_code,
    revoke_token,
    send_raw_message,
)
from app.models.assessment import AssessmentCreate
from app.models.application import (
    ApplicationCreate,
    ApplicationOutcomeCreate,
    ApprovalRequest,
    EmailDraftPayload,
)
from app.models.integration import (
    BrowserFillRequest,
    BrowserInspectRequest,
    GmailSendRequest,
)
from app.models.opportunity import SaveOpportunity
from app.routers.auth import get_active_principal, get_db
from app.services.classification.scoring import score_job_detailed
from app.services.intelligence.globalization import (
    normalize_country,
    normalize_country_list,
    normalize_currency,
    validate_timezone,
)
from app.services.persistence.firestore_candidate_domains import CandidateDomainStore
from app.services.persistence.firestore_shared import (
    FirestoreGmailRepository,
    SharedOpportunityStore,
)

router = APIRouter(tags=["workflows"])


def _now():
    return datetime.now(timezone.utc)


def _store(user, db):
    return CandidateDomainStore(db, user.uid)


def _require_verified(user):
    if not user.email_verified:
        raise HTTPException(
            403,
            "Verify your email address before this sensitive action",
        )


@router.get("/api/dashboard")
def dashboard(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = _store(user, db)

    return {
        "uid": user.uid,
        "opportunities": repo.list("saved_opportunities", 20),
        "applications": repo.list("applications", 20),
        "commitments": repo.list("commitments", 20),
        "outcomes": repo.list("outcomes", 20),
        "counts": {
            domain: len(repo.list(domain, 100))
            for domain in (
                "saved_opportunities",
                "assessments",
                "applications",
                "commitments",
                "outcomes",
            )
        },
    }


@router.post("/api/opportunities/{opportunity_id}/save")
def save_opportunity(
    opportunity_id: str,
    payload: SaveOpportunity,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    shared = SharedOpportunityStore(db).get_opportunity(opportunity_id)

    if not shared:
        raise HTTPException(404, "Opportunity not found")

    repo = _store(user, db)

    existing = [
        row
        for row in repo.list("saved_opportunities", 100)
        if row.get("opportunity_id") == opportunity_id
    ]

    if existing:
        return repo.update(
            "saved_opportunities",
            existing[0]["id"],
            {
                "notes": payload.notes,
                "disposition": payload.disposition,
                "track": payload.track,
            },
        )

    return repo.create(
        "saved_opportunities",
        {
            "opportunity_id": opportunity_id,
            "title": shared.get("title", ""),
            "employer": shared.get("company", ""),
            "url": shared.get("url", ""),
            "notes": payload.notes,
            "disposition": payload.disposition,
            "track": payload.track,
        },
    )


@router.post("/api/assessments")
def create_assessment(
    payload: AssessmentCreate,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    opp = SharedOpportunityStore(db).get_opportunity(payload.opportunity_id)

    if not opp:
        raise HTTPException(404, "Opportunity not found")

    pref_ref = (
        db.collection("users")
        .document(user.uid)
        .collection("settings")
        .document("preferences")
    )

    pref_snap = pref_ref.get()
    preferences = (
        (pref_snap.to_dict() or {})
        if pref_snap.exists
        else {
            "minimum_fit_score": 65,
            "residence_country": "",
            "citizenship": "",
            "work_authorisation_mode": "unknown",
            "compensation_currency": "",
            "timezone": "",
            "locale": "en",
            "tracks": [
                "Product",
                "Growth",
                "GTM",
                "Strategy",
                "Venture Capital",
                "Research & Finance",
                "Policy & Government",
                "Development & Institutions",
            ],
        }
    )

    score, track, eligibility, reasons, evidence = score_job_detailed(
        str(opp.get("title", "")),
        str(opp.get("location", "")),
        str(opp.get("description", "")),
        preferences,
    )

    snapshot = {
        "opportunity_id": payload.opportunity_id,
        "opportunity_hash": opp.get("content_hash"),
        "dimensions": payload.dimensions,
        "evidence_refs": payload.evidence_refs,
        "rationale": payload.rationale,
        "fit_score": score,
        "track": track,
        "eligibility": eligibility,
        "reasons": reasons,
        "eligibility_evidence": evidence,
        "assessed_at": _now().isoformat(),
    }

    result = _store(user, db).create(
        "assessments",
        {
            "opportunity_id": payload.opportunity_id,
            "snapshot": snapshot,
            "status": "draft",
        },
    )

    _store(user, db).append_snapshot(
        "assessments",
        result["id"],
        snapshot,
        "assessment_snapshot",
    )

    return result


@router.post("/api/applications")
def create_application(
    payload: ApplicationCreate,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    opp = SharedOpportunityStore(db).get_opportunity(payload.opportunity_id)

    if not opp:
        raise HTTPException(404, "Opportunity not found")

    body = {
        **payload.content,
        "opportunity_snapshot": {
            "id": payload.opportunity_id,
            "hash": opp.get("content_hash"),
            "title": opp.get("title"),
            "employer": opp.get("company"),
            "url": opp.get("url"),
        },
        "recipient": payload.recipient,
    }

    return _store(user, db).create_application(
        {
            "opportunity_id": payload.opportunity_id,
            "title": payload.title or opp.get("title", ""),
            "employer": payload.employer or opp.get("company", ""),
            "recipient": payload.recipient,
            "content": body,
        }
    )


@router.post("/api/applications/{application_id}/email-draft")
def save_application_email_draft(
    application_id: str,
    payload: EmailDraftPayload,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = _store(user, db)
    application = repo.get("applications", application_id)

    if not application:
        raise HTTPException(404, "Application not found")

    versions = repo.versions("applications", application_id, 100) or []

    current = next(
        (
            version
            for version in versions
            if version.get("version_id") == application.get("current_revision_id")
        ),
        None,
    )

    if not current:
        raise HTTPException(409, "Current application revision is missing")

    body = dict(current.get("payload") or {})
    body.update(
        {
            "recipient": payload.to,
            "email_subject": payload.subject,
            "email_body": payload.body,
            "email_draft_saved_at": _now().isoformat(),
        }
    )

    try:
        revision = repo.append_application_revision(
            application_id,
            body,
            expected_revision_id=application.get("current_revision_id"),
        )
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc

    return {
        "revision_id": revision.get("version_id"),
        "revision_hash": revision.get("payload_sha256"),
        "approval_invalidated": True,
        "message": (
            "Email draft is now part of the immutable application revision. "
            "Review and approve this exact revision before sending."
        ),
    }


@router.post("/api/applications/{application_id}/approve")
def approve_application(
    application_id: str,
    payload: ApprovalRequest,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    _require_verified(user)

    if payload.confirmation != "APPROVE THIS APPLICATION":
        raise HTTPException(400, "Exact approval phrase is required")

    repo = _store(user, db)
    application = repo.get("applications", application_id)

    if not application:
        raise HTTPException(404, "Application not found")

    if application.get("studio_stage") != "approval":
        raise HTTPException(
            409,
            "Move the application through Studio to the Approval stage first",
        )

    revision = application.get("current_revision_id")
    versions = repo.versions("applications", application_id, 100) or []

    snapshot = next(
        (
            version
            for version in versions
            if version.get("version_id") == revision
        ),
        None,
    )

    if not snapshot:
        raise HTTPException(409, "Current application revision is missing")

    try:
        result = repo.approve_application_atomic(
            application_id,
            revision,
            snapshot.get("payload_sha256"),
        )
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc

    if not result:
        raise HTTPException(404, "Application not found")

    return {
        **result,
        "application_id": application_id,
    }


@router.post("/api/applications/{application_id}/outcomes")
def record_application_outcome(
    application_id: str,
    payload: ApplicationOutcomeCreate,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Append a candidate-reported outcome tied to an owned application snapshot.

    Candidate-supplied evidence is recorded as a reference only. It is never
    promoted to independently verified employer confirmation by this endpoint.
    """
    try:
        observed = datetime.fromisoformat(
            payload.observed_at.replace("Z", "+00:00")
        )
    except ValueError as exc:
        raise HTTPException(
            422,
            "observed_at must be an ISO-8601 timestamp",
        ) from exc

    if observed.tzinfo is None:
        raise HTTPException(
            422,
            "observed_at must include a timezone",
        )

    repo = _store(user, db)
    application = repo.get("applications", application_id)

    if not application:
        raise HTTPException(404, "Application not found")

    record = {
        "application_id": application_id,
        "opportunity_id": application.get("opportunity_id"),
        "application_revision_id": application.get("current_revision_id"),
        "outcome": payload.outcome,
        "observed_at": observed.astimezone(timezone.utc).isoformat(),
        "source_type": payload.source_type,
        "evidence_reference": payload.evidence_reference,
        "notes": payload.notes,
        "provenance": "candidate_assertion",
        "verification_status": "unverified",
    }

    return repo.create("outcomes", record)


@router.get("/api/applications/{application_id}/outcomes")
def list_application_outcomes(
    application_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = _store(user, db)

    if not repo.get("applications", application_id):
        raise HTTPException(404, "Application not found")

    rows = [
        row
        for row in repo.list("outcomes", 100)
        if row.get("application_id") == application_id
    ]

    rows.sort(key=lambda row: row.get("observed_at", ""))

    return {
        "outcomes": rows,
        "count": len(rows),
        "verification": "candidate_assertions_unverified_unless_separately_verified",
    }


@router.post("/api/career-records/{domain}")
def create_career_record(
    domain: str,
    payload: dict,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    if domain == "outcomes":
        raise HTTPException(
            400,
            "Record outcomes against a specific application using "
            "/api/applications/{application_id}/outcomes",
        )

    mapping = {
        "commitments": "commitments",
        "compensation": "compensation_observations",
        "outcomes": "outcomes",
        "profile-evolution": "profile_evolution",
        "dispositions": "dispositions",
    }

    target = mapping.get(domain)

    if not target:
        raise HTTPException(404, "Career record type not found")

    return _store(user, db).create(target, payload)


@router.get("/api/career-records/{domain}")
def list_career_records(
    domain: str,
    limit: int = Query(50, ge=1, le=100),
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    mapping = {
        "commitments": "commitments",
        "compensation": "compensation_observations",
        "outcomes": "outcomes",
        "profile-evolution": "profile_evolution",
        "dispositions": "dispositions",
    }

    target = mapping.get(domain)

    if not target:
        raise HTTPException(404, "Career record type not found")

    return {
        "records": _store(user, db).list(target, limit),
    }


@router.get("/api/preferences")
def get_preferences(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    ref = (
        db.collection("users")
        .document(user.uid)
        .collection("settings")
        .document("preferences")
    )

    snap = ref.get()

    return (
        snap.to_dict()
        if snap.exists
        else {
            "minimum_fit_score": 65,
            "residence_country": "",
            "citizenship": "",
            "work_authorisation_mode": "unknown",
            "compensation_currency": "",
            "timezone": "",
            "locale": "en",
            "tracks": [
                "Product",
                "Growth",
                "GTM",
                "Strategy",
                "Venture Capital",
                "Research & Finance",
                "Policy & Government",
                "Development & Institutions",
            ],
        }
    )


@router.patch("/api/preferences")
def update_preferences(
    payload: dict,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    allowed = {
        "minimum_fit_score",
        "residence_country",
        "citizenship",
        "immigration_status",
        "work_authorisation_mode",
        "authorised_countries",
        "sponsorship_countries",
        "relocation_countries",
        "relocation_willingness",
        "include_visa_sponsorship",
        "include_roles_requiring_local_work_authorisation",
        "include_location_restricted_roles",
        "include_hybrid_onsite_outside_residence_country",
        "include_unverified_geography",
        "show_stale",
        "default_submit_mode",
        "compensation_currency",
        "compensation_minimum",
        "compensation_target",
        "compensation_preferred",
        "compensation_period",
        "tracks",
        "locale",
        "timezone",
    }

    changes = {
        key: value
        for key, value in payload.items()
        if key in allowed
    }

    if not changes:
        raise HTTPException(400, "No supported preference fields supplied")

    try:
        if "residence_country" in changes:
            name, code = normalize_country(changes["residence_country"])
            changes["residence_country"] = name
            changes["residence_country_code"] = code

        if "citizenship" in changes:
            name, code = normalize_country(changes["citizenship"])
            changes["citizenship"] = name
            changes["citizenship_country_code"] = code

        if "compensation_currency" in changes:
            changes["compensation_currency"] = normalize_currency(
                changes["compensation_currency"]
            )

        if "timezone" in changes:
            changes["timezone"] = validate_timezone(changes["timezone"])

        for field in (
            "authorised_countries",
            "sponsorship_countries",
            "relocation_countries",
        ):
            if field in changes:
                changes[field] = normalize_country_list(changes[field])

        if (
            "locale" in changes
            and changes["locale"]
            and len(str(changes["locale"])) > 35
        ):
            raise ValueError("Locale identifier is too long")

    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    if (
        "minimum_fit_score" in changes
        and not 0 <= int(changes["minimum_fit_score"]) <= 100
    ):
        raise HTTPException(
            400,
            "minimum_fit_score must be between 0 and 100",
        )

    ref = (
        db.collection("users")
        .document(user.uid)
        .collection("settings")
        .document("preferences")
    )

    ref.set(
        {
            **changes,
            "updated_at": _now(),
        },
        merge=True,
    )

    return ref.get().to_dict()


# ---- Gmail OAuth and send lifecycle -----------------------------------------


def _oauth_config():
    cfg = client_config()

    if not cfg.get("client_id") or not cfg.get("client_secret"):
        raise RuntimeError("Google OAuth client configuration is incomplete")

    return cfg


@router.post("/api/integrations/gmail/connect")
def gmail_connect(
    request: Request,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    redirect_uri = os.getenv(
        "GMAIL_REDIRECT_URI",
        str(request.base_url).rstrip("/")
        + "/api/integrations/gmail/callback",
    )

    url, state, verifier = authorization_url(redirect_uri)

    # State is one-time, UID-bound and PKCE verifier is server-side only.
    db.collection("gmail_oauth_states").document(state).create(
        {
            "uid": user.uid,
            "verifier": verifier,
            "redirect_uri": redirect_uri,
            "created_at": _now(),
            "expires_at": _now() + timedelta(minutes=10),
        }
    )

    return {
        "authorization_url": url,
        "expires_in_seconds": 600,
    }


@router.get("/api/integrations/gmail/callback")
def gmail_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db=Depends(get_db),
):
    if error:
        return RedirectResponse("/?gmail=denied", 303)

    if not code or not state:
        raise HTTPException(400, "Missing OAuth callback parameters")

    ref = db.collection("gmail_oauth_states").document(state)

    def consume(tx):
        snap = ref.get(transaction=tx)

        if not snap.exists:
            return None, "invalid"

        data = snap.to_dict() or {}

        if (
            data.get("consumed_at")
            or data.get("expires_at") is None
            or data.get("expires_at") <= _now()
        ):
            if not data.get("consumed_at"):
                if tx:
                    tx.update(
                        ref,
                        {
                            "status": "expired",
                            "expired_at": _now(),
                        },
                    )
                else:
                    ref.update(
                        {
                            "status": "expired",
                            "expired_at": _now(),
                        }
                    )

            return None, "expired_or_used"

        if (
            not data.get("uid")
            or not data.get("verifier")
            or not data.get("redirect_uri")
        ):
            return None, "invalid"

        changes = {
            "status": "consumed",
            "consumed_at": _now(),
        }

        if tx:
            tx.update(ref, changes)
        else:
            ref.update(changes)

        return data, None

    # Firestore transaction serializes competing callbacks; only one can win.
    tx = db.transaction()

    @firestore.transactional
    def consume_tx(transaction):
        return consume(transaction)

    try:
        data, error = consume_tx(tx)
    except Exception as exc:
        raise HTTPException(
            503,
            "Unable to securely consume OAuth state",
        ) from exc

    if error:
        raise HTTPException(
            400,
            "OAuth state is invalid, expired or already used",
        )

    try:
        token, email = exchange_code(
            code,
            data["redirect_uri"],
            data["verifier"],
        )
    except Exception as exc:
        raise HTTPException(502, "Google OAuth exchange failed") from exc

    account = db.collection("users").document(data["uid"]).get()
    account_data = (account.to_dict() or {}) if account.exists else {}

    if (
        account_data.get("account_status") in {"DELETION_PENDING", "DELETED"}
        or account_data.get("deletion_lock")
    ):
        try:
            revoke_token(token)
        except Exception:
            pass

        raise HTTPException(
            410,
            "This account is being deleted; Gmail was not connected",
        )

    FirestoreGmailRepository(db, data["uid"]).save_connection(
        encrypt_token(token),
        email,
        token.get("scope", "").split(),
        token.get("expires_at"),
    )

    return RedirectResponse("/?gmail=connected", 303)


@router.get("/api/integrations/gmail")
def gmail_status(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = FirestoreGmailRepository(db, user.uid)
    connection = repo.connection()

    return {
        "connected": bool(
            connection and connection.get("status") == "connected"
        ),
        "email": (connection or {}).get("email"),
        "status": (connection or {}).get("status", "disconnected"),
        "sends": repo.list_sends(50),
    }


@router.post("/api/integrations/gmail/send")
def gmail_send(
    payload: GmailSendRequest,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    _require_verified(user)

    if payload.confirmation != "SEND THIS APPLICATION EMAIL":
        raise HTTPException(
            400,
            "Exact send confirmation phrase is required",
        )

    repo = _store(user, db)
    application = repo.get("applications", payload.application_id)

    if not application:
        raise HTTPException(404, "Application not found")

    revision = application.get("current_revision_id")
    versions = repo.versions("applications", payload.application_id, 100) or []

    current = next(
        (
            version
            for version in versions
            if version.get("version_id") == revision
        ),
        None,
    )

    if (
        not current
        or application.get("studio_stage") != "ready"
        or application.get("approval_status") != "approved"
        or application.get("approved_revision_id") != revision
        or application.get("approved_revision_hash")
        != current.get("payload_sha256")
    ):
        raise HTTPException(
            409,
            "The exact current application revision has not been approved",
        )

    approved_payload = current.get("payload") or {}

    if (
        approved_payload.get("recipient", "").strip().casefold()
        != payload.to.strip().casefold()
        or approved_payload.get("email_subject") != payload.subject
        or approved_payload.get("email_body") != payload.body
    ):
        raise HTTPException(
            409,
            "Recipient, subject and body must exactly match the approved application revision",
        )

    gmail = FirestoreGmailRepository(db, user.uid)
    connection = gmail.connection()

    if not connection or connection.get("status") != "connected":
        raise HTTPException(409, "Connect Gmail first")

    # One send reservation per immutable revision. Reservation and approval
    # revalidation share one Firestore transaction to close the edit/send race.
    send_key = hashlib.sha256(
        f"{user.uid}|{payload.application_id}|{revision}".encode()
    ).hexdigest()

    try:
        reservation, record = gmail.reserve_approved_application_send(
            send_key,
            {
                "to": payload.to,
                "subject": payload.subject,
                "client_idempotency_key": payload.idempotency_key,
            },
            payload.application_id,
            revision,
            current.get("payload_sha256"),
            payload.to,
            payload.subject,
            payload.body,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

    if not reservation:
        raise HTTPException(
            409,
            "A send attempt already exists for this application revision. "
            "Check Gmail Sent and Vardinal send history; uncertain sends are never "
            "retried automatically.",
        )

    try:
        token = decrypt_token(connection["encrypted_token"])

        message = EmailMessage()
        message["To"] = payload.to
        message["Subject"] = payload.subject
        message.set_content(payload.body)

        result, token = send_raw_message(token, message.as_bytes())

        gmail.save_connection(
            encrypt_token(token),
            connection["email"],
            connection.get("scopes", []),
            token.get("expires_at"),
        )

        gmail.finish_send(
            send_key,
            {
                "status": "sent",
                "gmail_message_id": result.get("id"),
                "gmail_thread_id": result.get("threadId"),
                "accepted_at": _now(),
                "delivery_status": "unknown",
            },
        )

        return {
            "status": "sent",
            "gmail_message_id": result.get("id"),
            "delivery_status": "unknown",
            "meaning": (
                "Gmail accepted the send request; employer delivery or "
                "receipt is not confirmed."
            ),
        }

    except Exception as exc:
        # If request outcome is uncertain, preserve the reservation as unknown.
        try:
            gmail.finish_send(
                send_key,
                {
                    "status": "unknown",
                    "error": str(exc)[:1000],
                    "delivery_status": "unknown",
                },
            )
        except Exception:
            pass

        raise HTTPException(
            502,
            "Gmail send outcome is uncertain. Check Gmail Sent and Vardinal send "
            "history before any further attempt.",
        ) from exc


@router.delete("/api/integrations/gmail")
def gmail_disconnect(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    ref = (
        db.collection("users")
        .document(user.uid)
        .collection("integrations")
        .document("gmail")
    )

    snap = ref.get()

    if not snap.exists:
        return {
            "disconnected": True,
            "provider_revocation": "not_applicable",
        }

    data = snap.to_dict() or {}
    encrypted = data.get("encrypted_token")

    if encrypted:
        try:
            token = decrypt_token(encrypted)
            revoke_token(token)
            provider_status = "revoked"
            request_id = None

        except Exception as exc:
            # Move the encrypted grant into a restricted, durable revocation
            # queue; immediately clear it from the active integration so
            # sending is disabled.
            request_id = uuid.uuid4().hex

            db.collection("gmail_revocation_requests").document(
                request_id
            ).create(
                {
                    "owner_uid": user.uid,
                    "encrypted_token": encrypted,
                    "status": "pending",
                    "attempt_count": 0,
                    "last_error": str(exc)[:500],
                    "created_at": _now(),
                }
            )

            provider_status = "pending"

        ref.update(
            {
                "status": "disconnected",
                "encrypted_token": "",
                "provider_revocation": provider_status,
                "revocation_request_id": request_id,
                "disconnected_at": _now(),
            }
        )

        return {
            "disconnected": True,
            "provider_revocation": provider_status,
            "revocation_request_id": request_id,
        }

    ref.update(
        {
            "status": "disconnected",
            "encrypted_token": "",
            "provider_revocation": "not_applicable",
            "disconnected_at": _now(),
        }
    )

    return {
        "disconnected": True,
        "provider_revocation": "not_applicable",
    }


# ---- Browser assistant: one isolated persistent profile per UID and employer host ----


@router.post("/api/browser/inspect")
async def browser_inspect(
    payload: BrowserInspectRequest,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    try:
        result = await inspect_form(str(payload.url), uid=user.uid)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)[:500]) from exc
    except Exception as exc:
        raise HTTPException(400, str(exc)[:500]) from exc

    workflow_id = uuid.uuid4().hex
    profile_key = _profile_key(str(payload.url), user.uid)

    (
        db.collection("users")
        .document(user.uid)
        .collection("browser_profiles")
        .document(profile_key)
        .set(
            {
                "owner_uid": user.uid,
                "profile_key": profile_key,
                "host": str(payload.url.host),
                "updated_at": _now(),
            },
            merge=True,
        )
    )

    (
        db.collection("users")
        .document(user.uid)
        .collection("browser_workflows")
        .document(workflow_id)
        .create(
            {
                "owner_uid": user.uid,
                "application_id": payload.application_id,
                "url": result.get("url"),
                "inspection": result,
                "status": "inspected",
                "created_at": _now(),
                "updated_at": _now(),
            }
        )
    )

    work_item = CandidateDomainStore(db, user.uid).create(
        "work_items",
        {
            "kind": "application_form_inspection",
            "title": result.get("title") or "Application form inspection",
            "source_url": result.get("url"),
            "input_text": "",
            "context": {
                "workflow_id": workflow_id,
                "ats": result.get("ats"),
                "field_count": len(result.get("fields") or []),
                "inspection": result,
            },
            "application_id": payload.application_id,
            "status": "completed",
        },
    )

    if payload.application_id:
        from app.services.application.intelligence import reconfigure_application_from_evidence
        try:
            reconfigure_application_from_evidence(CandidateDomainStore(db, user.uid), payload.application_id)
        except RuntimeError as exc:
            raise HTTPException(409, "Application changed while Studio configuration was being updated") from exc

    return {
        "workflow_id": workflow_id,
        "work_item_id": work_item["id"],
        **result,
    }


@router.post("/api/browser/fill")
async def browser_fill(
    payload: BrowserFillRequest,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    ref = (
        db.collection("users")
        .document(user.uid)
        .collection("browser_workflows")
        .document(payload.workflow_id)
    )

    snap = ref.get()

    if not snap.exists or (snap.to_dict() or {}).get("owner_uid") != user.uid:
        raise HTTPException(404, "Browser workflow not found")

    state = snap.to_dict() or {}

    if state.get("url") != str(payload.url):
        raise HTTPException(
            409,
            "URL differs from the inspected workflow",
        )

    # Reinspect and require explicit selector keys from the latest inspection.
    inspected = {
        field.get("selector_key")
        for field in state.get("inspection", {}).get("fields", [])
    }

    if any(
        field.get("selector_key") not in inspected
        for field in payload.fields
    ):
        raise HTTPException(
            409,
            "A selected field is not part of the saved inspection",
        )

    try:
        result = await fill_form(
            str(payload.url),
            payload.fields,
            uid=user.uid,
        )
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)[:500]) from exc
    except Exception as exc:
        raise HTTPException(400, str(exc)[:500]) from exc

    ref.update(
        {
            "last_fill": result,
            "status": "filled_or_partially_filled",
            "updated_at": _now(),
        }
    )

    work_items = CandidateDomainStore(db, user.uid).list("work_items", 100)
    for item in work_items:
        context = item.get("context") or {}
        if context.get("workflow_id") == payload.workflow_id:
            CandidateDomainStore(db, user.uid).update(
                "work_items",
                item["id"],
                {"context": {**context, "last_fill": result}, "status": "completed"},
            )
            break

    return result