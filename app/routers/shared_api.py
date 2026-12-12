
"""Authenticated API for shared opportunity intelligence."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import uuid

from collections import Counter
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from app.core.config import settings
from app.core.firebase import Principal

from app.discovery.company_intelligence import coverage_summary
from app.discovery.company_site_discovery import (
    parse_company_page,
    parse_sitemap_xml,
)
from app.discovery.global_source_registry import (
    operational_source_catalog,
)
from app.discovery.source_operations import (
    canonical_domain,
    coverage_diagnostics,
    detect_ats,
    stable_employer_key,
)
from app.discovery.sources import (
    _assert_public_https,
    _safe_career_get,
    robots_ok,
    career_page,
    greenhouse,
)

from app.integrations.browser_assistant import validate_public_url

from app.models.discovery import (
    CompanySiteScanPayload,
    CompanyWatchPayload,
    EmployerDiscoveryPayload,
)
from app.models.opportunity import OpportunitySharePayload

from app.routers.auth import get_active_principal, get_db

from app.services.billing.service import (
    BillingService,
    QuotaExceeded,
)

from app.services.persistence.firestore_candidate_domains import (
    CandidateDomainStore,
)
from app.services.persistence.firestore_discovery import (
    CandidateCompanyDiscoveryAdapter,
)
from app.services.persistence.firestore_discovery_queue import (
    get_discovery_request,
    reserve_discovery_request,
    update_discovery_request,
)
from app.services.persistence.firestore_shared import (
    SharedOpportunityStore,
)


log = logging.getLogger("vardinal.api.discovery")

router = APIRouter(
    prefix="/api/discovery",
    tags=["Shared discovery"],
)


# Known custom-branded career websites whose vacancies are published
# through a public Greenhouse job board.
#
# Keys are career-site hostnames or parent domains.
# Values are Greenhouse board identifiers.
#
# This is deliberately an explicit mapping. Do not infer arbitrary
# third-party board identifiers from company names or page titles.
KNOWN_GREENHOUSE_BOARDS = {
    "datadoghq.com": "datadog",
}


def greenhouse_board_for_host(hostname: str) -> str | None:
    """Resolve a known Greenhouse board from a company website hostname."""

    host = str(hostname or "").lower().rstrip(".")

    if not host:
        return None

    for domain, board_id in KNOWN_GREENHOUSE_BOARDS.items():
        if host == domain or host.endswith("." + domain):
            return board_id

    return None


@router.get("/opportunities")
def opportunities(
    limit: int = Query(50, ge=1, le=100),
    cursor: str | None = None,
    query: str | None = Query(None, max_length=120),
    country_code: str | None = Query(None, min_length=2, max_length=2),
    eligibility: str | None = None,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    try:
        page = SharedOpportunityStore(db).search_opportunities(
            limit=limit,
            cursor=cursor,
            query=query,
            country_code=country_code,
            eligibility=eligibility,
        )

        return {
            "opportunities": page["items"],
            "next_cursor": page["next_cursor"],
            "has_more": page["has_more"],
            "page_size": page["page_size"],
            "search_mode": page["search_mode"],
        }

    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    except Exception as exc:
        log.exception(
            "Explore opportunity search failed for uid=%s",
            user.uid,
        )
        raise HTTPException(
            503,
            "Shared opportunity store unavailable",
        ) from exc


@router.get("/opportunities/{opportunity_id}")
def opportunity(
    opportunity_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    row = SharedOpportunityStore(db).get_opportunity(opportunity_id)

    if not row:
        raise HTTPException(404, "Opportunity not found")

    return row


@router.get("/runs")
def runs(
    limit: int = Query(20, ge=1, le=100),
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    return {
        "runs": SharedOpportunityStore(db).recent_discovery_runs(limit)
    }


@router.post("/run", status_code=202)
def run_discovery(
    payload: dict | None = None,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
    ),
):
    """Queue a candidate-requested shared discovery refresh.

    Provider discovery remains worker-controlled. This endpoint does not
    execute provider collectors inside the HTTP request.
    """
    payload = payload or {}

    query = str(payload.get("query") or "").strip() or None
    country_code = (
        str(payload.get("country_code") or "").strip().upper() or None
    )

    if query and len(query) > 120:
        raise HTTPException(
            422,
            "query must be 120 characters or fewer",
        )

    if country_code and not re.fullmatch(r"[A-Z]{2}", country_code):
        raise HTTPException(
            422,
            "country_code must be an ISO alpha-2 code",
        )

    if idempotency_key:
        if len(idempotency_key) > 200:
            raise HTTPException(
                400,
                "Idempotency-Key is too long",
            )

        request_id = hashlib.sha256(
            f"{user.uid}|{idempotency_key}".encode()
        ).hexdigest()[:40]
    else:
        request_id = uuid.uuid4().hex

    try:
        created, existing = reserve_discovery_request(
            db,
            request_id=request_id,
            uid=user.uid,
            query=query,
            country_code=country_code,
        )

    except Exception as exc:
        log.exception(
            "Could not reserve discovery request for uid=%s",
            user.uid,
        )
        raise HTTPException(
            503,
            "Could not queue the discovery request",
        ) from exc

    if not created:
        if existing.get("owner_uid") != user.uid:
            raise HTTPException(
                404,
                "Discovery request not found",
            )

        return {
            "request_id": request_id,
            "status": existing.get("status", "unknown"),
            "new_count": existing.get("new_count"),
            "created": False,
        }

    try:
        BillingService(db).consume(
            user.uid,
            "scans",
        )

    except QuotaExceeded as exc:
        update_discovery_request(
            db,
            request_id,
            {
                "status": "rejected",
                "error": exc.detail(),
                "finished_at": datetime.now(timezone.utc),
            },
        )

        raise HTTPException(
            402,
            detail=exc.detail(),
        ) from exc

    except Exception as exc:
        log.exception(
            "Could not consume scan allowance for uid=%s",
            user.uid,
        )

        update_discovery_request(
            db,
            request_id,
            {
                "status": "failed",
                "error": "Could not reserve scan allowance",
                "finished_at": datetime.now(timezone.utc),
            },
        )

        raise HTTPException(
            503,
            "Could not reserve scan allowance",
        ) from exc

    try:
        update_discovery_request(
            db,
            request_id,
            {
                "status": "queued",
                "queued_at": datetime.now(timezone.utc),
                "billing_reservation_expires_at": None,
            },
        )

    except Exception as exc:
        log.exception(
            "Scan allowance consumed but request could not be queued: %s",
            request_id,
        )

        raise HTTPException(
            503,
            (
                "The scan allowance was consumed, but the request "
                "could not be queued. Contact support with request ID "
                f"{request_id}."
            ),
        ) from exc

    return {
        "request_id": request_id,
        "status": "queued",
        "new_count": None,
        "created": True,
    }


@router.get("/run/{request_id}")
def discovery_request_status(
    request_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Return the status of a discovery request owned by this candidate."""
    request = get_discovery_request(db, request_id)

    if not request or request.get("owner_uid") != user.uid:
        raise HTTPException(
            404,
            "Discovery request not found",
        )

    return {
        "request_id": request_id,
        "status": request.get("status"),
        "new_count": request.get("new_count"),
        "run_id": request.get("run_id"),
        "error": request.get("error"),
        "created_at": request.get("created_at"),
        "started_at": request.get("started_at"),
        "finished_at": request.get("finished_at"),
    }


@router.get("/employers")
def employers(
    limit: int = Query(100, ge=1, le=200),
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Return only employer submissions belonging to the current candidate."""

    rows = (
        db.collection("candidate_source_submissions")
        .where("discovered_by_uid", "==", user.uid)
        .order_by("created_at", direction="DESCENDING")
        .limit(limit)
        .stream()
    )

    return {
        "employers": [
            {
                "id": snap.id,
                **(snap.to_dict() or {}),
            }
            for snap in rows
        ]
    }


@router.get("/company-watches")
def list_company_watches(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    rows = (
        db.collection("users")
        .document(user.uid)
        .collection("company_watches")
        .order_by("updated_at", direction="DESCENDING")
        .limit(200)
        .stream()
    )

    return {
        "company_watches": [
            {"id": snapshot.id, **(snapshot.to_dict() or {})}
            for snapshot in rows
        ]
    }


@router.post("/company-watches")
def create_company_watch(
    payload: CompanyWatchPayload,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    try:
        validate_public_url(str(payload.career_url))
    except Exception as exc:
        raise HTTPException(
            400,
            "Career page must be a public HTTPS URL",
        ) from exc

    # Company watches use the dream_companies active-object entitlement.
    try:
        BillingService(db).check_capacity(
            user.uid,
            "dream_companies",
        )
    except QuotaExceeded as exc:
        raise HTTPException(402, detail=exc.detail()) from exc

    key = uuid.uuid4().hex
    now = datetime.now(timezone.utc)

    (
        db.collection("users")
        .document(user.uid)
        .collection("company_watches")
        .document(key)
        .create(
            {
                "name": payload.name,
                "career_url": str(payload.career_url),
                "enabled": payload.enabled,
                "owner_uid": user.uid,
                "created_at": now,
                "updated_at": now,
                "last_scanned_at": None,
                "last_error": "",
            }
        )
    )

    return {
        "id": key,
        "name": payload.name,
        "career_url": str(payload.career_url),
        "enabled": payload.enabled,
    }


@router.patch("/company-watches/{watch_id}")
def update_company_watch(
    watch_id: str,
    payload: dict,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    ref = (
        db.collection("users")
        .document(user.uid)
        .collection("company_watches")
        .document(watch_id)
    )
    snapshot = ref.get()

    if not snapshot.exists:
        raise HTTPException(404, "Company watch not found")

    data = snapshot.to_dict() or {}

    if data.get("owner_uid") not in {None, user.uid}:
        raise HTTPException(404, "Company watch not found")

    changes = {
        key: value
        for key, value in payload.items()
        if key in {"name", "enabled"}
    }

    if "career_url" in payload:
        try:
            validate_public_url(str(payload["career_url"]))
        except Exception as exc:
            raise HTTPException(
                400,
                "Career page must be a public HTTPS URL",
            ) from exc

        changes["career_url"] = str(payload["career_url"])

    if not changes:
        raise HTTPException(400, "No supported changes supplied")

    ref.update(
        {
            **changes,
            "updated_at": datetime.now(timezone.utc),
        }
    )

    return {
        "id": watch_id,
        **(ref.get().to_dict() or {}),
    }


@router.delete("/company-watches/{watch_id}")
def delete_company_watch(
    watch_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    ref = (
        db.collection("users")
        .document(user.uid)
        .collection("company_watches")
        .document(watch_id)
    )
    snapshot = ref.get()

    if (
        not snapshot.exists
        or (snapshot.to_dict() or {}).get("owner_uid")
        not in {None, user.uid}
    ):
        raise HTTPException(404, "Company watch not found")

    ref.delete()

    return {
        "deleted": True,
        "id": watch_id,
    }


@router.get("/source-catalog")
def source_catalog(
    region: str | None = None,
    country_code: str | None = None,
    user: Principal = Depends(get_active_principal),
):
    """Curated global source directory; cataloguing is not equivalent to ingestion."""
    rows = operational_source_catalog()

    if region:
        key = region.strip().lower()

        if key not in {
            "africa",
            "europe",
            "asia_pacific",
            "middle_east",
            "americas",
            "global",
        }:
            raise HTTPException(400, "Unsupported region")

        rows = [row for row in rows if row["region"] == key]

    if country_code:
        code = country_code.strip().upper()
        rows = [
            row
            for row in rows
            if row["country_code"] in {code, "INT", "EU"}
        ]

    return {
        "sources": rows,
        "count": len(rows),
        "integration_status": "per_source; see each source record",
        "coverage_warning": (
            "A listed source is a research target, not proof that its "
            "vacancies are ingested, current, complete, or representative."
        ),
    }


@router.get("/coverage")
def opportunity_coverage(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Bounded sample coverage telemetry; never presented as market completeness."""

    rows = SharedOpportunityStore(db).list_opportunities(
        limit=200,
        active_only=True,
    )

    countries = Counter()
    sources = Counter()
    freshness = Counter()

    now = datetime.now(timezone.utc)

    for row in rows:
        geography = row.get("geography") or {}
        code = geography.get("country_code")

        if code:
            countries[code] += 1

        for source_name in row.get("source_names", []) or []:
            sources[str(source_name)] += 1

        stamp = row.get("last_seen_at")

        try:
            age = (
                now - stamp.replace(tzinfo=timezone.utc)
                if stamp.tzinfo is None
                else now - stamp
            ).days

            freshness[
                "recent" if age <= 7
                else "aging" if age <= 30
                else "stale"
            ] += 1

        except Exception:
            freshness["unknown"] += 1

    return {
        "method": "bounded_latest_200_sample_v1",
        "sample_size": len(rows),
        "country_counts": dict(countries),
        "source_counts": dict(sources),
        "freshness_counts": dict(freshness),
        "warning": (
            "This is a bounded sample of indexed records, not country-level "
            "market share, source completeness, or total vacancy coverage."
        ),
    }


def require_source_operator(user: Principal):
    """Restrict detailed provider telemetry to explicitly trusted operators."""

    roles = user.claims.get("roles") or []

    if isinstance(roles, str):
        roles = [roles]

    allowlist = {
        item.strip()
        for item in os.getenv("VARDINAL_OPERATOR_UIDS", "").split(",")
        if item.strip()
    }

    if (
        user.claims.get("admin") is True
        or user.claims.get("operator") is True
        or any(
            str(role).lower() in {"admin", "operator"}
            for role in roles
        )
        or user.uid in allowlist
    ):
        return user

    raise HTTPException(
        403,
        "Source operations telemetry is restricted to Vardinal operators",
    )


@router.get("/operations/health")
def source_operations_health(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Detailed provider telemetry is operator-only; the curated catalogue remains candidate-readable."""

    require_source_operator(user)

    health = []

    for snapshot in db.collection("source_health").stream():
        health.append(
            {
                "id": snapshot.id,
                **(snapshot.to_dict() or {}),
            }
        )

    failure_states = {
        "partial_failure",
        "failed",
        "rate_limited",
        "provider_unavailable",
    }

    health.sort(
        key=lambda item: (
            item.get("status") not in failure_states,
            item.get("source", ""),
        )
    )

    rows = SharedOpportunityStore(db).list_opportunities(
        limit=200,
        active_only=True,
    )

    coverage = opportunity_coverage_snapshot(
        rows,
        operational_source_catalog(),
    )

    now = datetime.now(timezone.utc)

    for item in health:
        stamp = item.get("last_success_at")

        if stamp:
            stamp = (
                stamp.replace(tzinfo=timezone.utc)
                if stamp.tzinfo is None
                else stamp
            )
            item["freshness_hours"] = round(
                (now - stamp).total_seconds() / 3600,
                1,
            )
        else:
            item["freshness_hours"] = None

    return {
        "sources": health,
        "source_count": len(health),
        "coverage": coverage,
        "as_of": now.isoformat(),
        "warning": (
            "Vacancy counts are bounded indexed samples, not market totals "
            "or proof of national completeness."
        ),
    }


def opportunity_coverage_snapshot(rows, catalogue):
    return coverage_diagnostics(rows, catalogue)


@router.post("/employers/discover", include_in_schema=False)
@router.post("/opportunities/suggest-source")
async def discover_employer(
    payload: EmployerDiscoveryPayload,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Accept a candidate-submitted public careers source lead for review."""

    url = str(payload.careers_url)
    website = str(payload.website or payload.careers_url)

    try:
        _assert_public_https(url)

        if not await robots_ok(url):
            raise ValueError(
                "robots.txt disallows access or could not be checked"
            )

        response = await _safe_career_get(url)

        if "text/html" not in response.headers.get(
            "content-type",
            "text/html",
        ).lower():
            raise ValueError(
                "Careers URL did not return an HTML page"
            )

        html = response.text[:2_000_000]
        ats = detect_ats(str(response.url), html)

        careers_domain = canonical_domain(str(response.url))
        website_domain = canonical_domain(website)

        # A submitted corporate domain must be the same registrable host as the
        # validated careers page. Until independently established, keep it out of
        # the canonical shared employer directory.
        #
        # Accept an exact host or a supplied parent domain (e.g. company.com
        # for careers.company.com). Do not use a naive last-two-label rule:
        # that incorrectly treats unrelated hosts under co.uk as the same firm.
        related_domain = (
            careers_domain == website_domain
            or careers_domain.endswith("." + website_domain)
        )

        if payload.website and not related_domain:
            raise ValueError(
                "Website domain must match or be the parent of the "
                "validated careers-page domain. Submit the matching "
                "employer domain or omit website."
            )

        key = stable_employer_key(payload.name, careers_domain)
        stamp = datetime.now(timezone.utc)

        doc = {
            "name": payload.name.strip(),
            "proposed_canonical_key": key,
            "website": website if payload.website else "",
            "website_domain": website_domain if payload.website else "",
            "careers_url": str(response.url),
            "careers_domain": careers_domain,
            "ats": ats,
            "discovery_status": "submitted_for_review",
            "verification_level": (
                "careers_page_reachable_ats_fingerprint_only"
            ),
            "discovered_by_uid": user.uid,
            "last_checked_at": stamp,
            "updated_at": stamp,
            "evidence": {
                "method": "public_careers_page_html_link_fingerprint",
                "http_status": response.status_code,
                "final_url": str(response.url),
            },
        }

        # Each submission is immutable evidence; candidate input cannot overwrite
        # a canonical employer record or another submitter's evidence.
        submission_id = hashlib.sha256(
            f"{user.uid}|{key}|{str(response.url)}".encode()
        ).hexdigest()[:40]

        (
            db.collection("candidate_source_submissions")
            .document(submission_id)
            .set(
                {
                    **doc,
                    "submission_id": submission_id,
                    "submission_kind": "candidate_discovery_source_lead",
                    "created_at": stamp,
                },
                merge=False,
            )
        )

        return {
            "employer": {
                "id": submission_id,
                **doc,
            },
            "message": (
                "Public careers source validated and submitted for "
                "candidate-discovery review. No employer was contacted, "
                "and the source has not been promoted to the shared "
                "discovery index."
            ),
        }

    except ValueError as exc:
        log.error(
            "ValueError in discover_employer: %s",
            str(exc),
        )
        raise HTTPException(400, str(exc)) from exc

    except Exception as exc:
        log.exception(
            "Unexpected error in discover_employer"
        )
        raise HTTPException(
            500,
            f"DEBUG: {type(exc).__name__}: {str(exc)}",
        ) from exc


@router.get("/employers/pending")
def list_pending_employer_submissions(
    limit: int = Query(50, ge=1, le=200),
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Return only this candidate's employer submissions awaiting verification."""

    rows = (
        db.collection("candidate_source_submissions")
        .where("discovered_by_uid", "==", user.uid)
        .order_by("created_at", direction="DESCENDING")
        .limit(300)
        .stream()
    )

    pending_statuses = {
        "submitted_for_review",
        "pending_review",
    }

    submissions = []

    for snap in rows:
        data = snap.to_dict() or {}

        if data.get("discovery_status") not in pending_statuses:
            continue

        submissions.append({
            "id": snap.id,
            "name": data.get("name"),
            "website": (
                data.get("website")
                or data.get("official_website")
                or data.get("careers_url")
            ),
            "website_domain": data.get("website_domain"),
            "careers_url": data.get("careers_url"),
            "careers_domain": data.get("careers_domain"),
            "ats": data.get("ats"),
            "discovery_status": data.get("discovery_status"),
            "verification_level": data.get("verification_level"),
            "created_at": data.get("created_at"),
        })

        if len(submissions) >= limit:
            break

    return {
        "submissions": submissions,
        "count": len(submissions),
    }


@router.get("/operations/national-api-access")
def national_api_access(
    user: Principal = Depends(get_active_principal),
):
    """Access checklist; credentials are supplied by the operator, never collected in candidate UI."""

    return {
        "integrations": [
            {
                "country_code": "US",
                "source": "USAJOBS",
                "access": "credentialed_official_api",
                "configured": bool(
                    settings.usajobs_api_key
                    and settings.usajobs_user_agent
                ),
                "required_environment": [
                    "USAJOBS_API_KEY",
                    "USAJOBS_USER_AGENT",
                ],
                "next_step": (
                    "Obtain an approved API key and set a monitored "
                    "contact User-Agent."
                ),
            },
            {
                "country_code": "FR",
                "source": "France Travail",
                "access": "official_api_access_review_required",
                "configured": False,
                "required_environment": [
                    "FRANCE_TRAVAIL_CLIENT_ID",
                    "FRANCE_TRAVAIL_CLIENT_SECRET",
                ],
                "next_step": (
                    "Apply for the appropriate API product and confirm "
                    "redistribution terms before integration."
                ),
            },
            {
                "country_code": "EU",
                "source": "EURES",
                "access": "national_partner_or_authorized_feed",
                "configured": False,
                "required_environment": [],
                "next_step": (
                    "Establish authorized data access with participating "
                    "employment services; no unauthorised scraping."
                ),
            },
            {
                "country_code": "CA",
                "source": "Job Bank Canada",
                "access": (
                    "official_feed_or_partnership_not_established"
                ),
                "configured": False,
                "required_environment": [],
                "next_step": (
                    "Seek official data-sharing/API access; retain "
                    "source-link discovery until approved."
                ),
            },
        ],
        "security": (
            "API secrets belong in deployment secret storage, never "
            "candidate-facing forms or Firestore source catalogue documents."
        ),
    }


@router.post("/employers/scan-site", include_in_schema=False)
@router.post("/opportunities/scan-company")
async def scan_company_site(
    payload: CompanySiteScanPayload,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Scan an employer and ingest vacancies into the candidate's private workspace.

    Unlike scheduled discovery, this endpoint does not publish manually
    scanned vacancies into the shared opportunity index.
    """

    website = ""

    try:
        # ---------------------------------------------------------
        # 1. Validate and normalize the submitted URL
        # ---------------------------------------------------------

        raw_website = payload.website

        if raw_website is None:
            raise ValueError("A company website URL is required.")

        website = str(raw_website).strip()

        if not website:
            raise ValueError("A company website URL is required.")

        validated_url = _assert_public_https(website)
        website = validated_url.geturl()

        if not await robots_ok(website):
            raise HTTPException(
                status_code=403,
                detail=(
                    "Company website does not permit automated scanning."
                ),
            )

        # ---------------------------------------------------------
        # 2. Consume scan allowance
        # ---------------------------------------------------------

        scan_limits = BillingService(db).consume(
            user.uid,
            "scans",
        )

        # ---------------------------------------------------------
        # 3. Safely fetch the submitted company page
        # ---------------------------------------------------------

        response = await _safe_career_get(website)

        content_type = response.headers.get(
            "content-type",
            "",
        ).lower()

        if "text/html" not in content_type:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Company website did not return a valid HTML page."
                ),
            )

        final_url = str(response.url)
        final_domain = canonical_domain(final_url)
        submitted_domain = canonical_domain(website)

        final_parsed = urlparse(final_url)
        original_hostname = (
            final_parsed.hostname or ""
        ).lower().rstrip(".")

        # ---------------------------------------------------------
        # 4. Parse the company careers page
        # ---------------------------------------------------------

        parsed = parse_company_page(
            response.text,
            final_url,
        )

        career_urls = parsed.get("career_links", []) or []
        sitemap_urls = parsed.get("sitemap_urls", []) or []

        detected_ats = parsed.get("ats_detection") or {
            "provider": "unknown",
            "confidence": "none",
            "evidence": "no_known_domain_signature",
        }

        if not isinstance(detected_ats, dict):
            detected_ats = {
                "provider": "unknown",
                "confidence": "none",
                "evidence": "invalid_ats_detection_result",
            }

        scan_errors = []

        # ---------------------------------------------------------
        # 5. Resolve the candidate's private company record
        # ---------------------------------------------------------

        verified_statuses = {
            "verified_for_user",
            "candidate_verified",
            "promoted_to_directory",
        }

        match_domains = {
            str(value).lower()
            for value in (
                final_domain,
                submitted_domain,
            )
            if value
        }

        candidate_submissions = (
            db.collection("candidate_source_submissions")
            .where("discovered_by_uid", "==", user.uid)
            .limit(300)
            .stream()
        )

        matching_submissions = []

        for snap in candidate_submissions:
            data = snap.to_dict() or {}

            existing_domains = {
                str(data.get("careers_domain") or "").lower(),
                str(data.get("website_domain") or "").lower(),
            }

            for existing_url in (
                data.get("careers_url"),
                data.get("website"),
                data.get("official_website"),
            ):
                if not existing_url:
                    continue

                try:
                    existing_domains.add(
                        canonical_domain(str(existing_url)).lower()
                    )
                except Exception:
                    pass

            if match_domains.intersection(existing_domains):
                matching_submissions.append(snap)

        # Prefer a previously verified candidate record.
        primary_submission = next(
            (
                snap
                for snap in matching_submissions
                if (
                    (snap.to_dict() or {}).get("discovery_status")
                    in verified_statuses
                )
            ),
            matching_submissions[0]
            if matching_submissions
            else None,
        )

        stamp = datetime.now(timezone.utc)

        company_key = stable_employer_key(
            payload.name,
            final_domain,
        )

        if primary_submission:
            company_id = primary_submission.id
            company_ref = primary_submission.reference
            previous_company_data = (
                primary_submission.to_dict() or {}
            )

        else:
            # This is deliberately the same deterministic identity
            # scheme used by discover_employer().
            company_id = hashlib.sha256(
                (
                    f"{user.uid}|{company_key}|{final_url}"
                ).encode()
            ).hexdigest()[:40]

            company_ref = (
                db.collection("candidate_source_submissions")
                .document(company_id)
            )

            previous_company_data = (
                company_ref.get().to_dict() or {}
            )

        if (
            previous_company_data.get("discovered_by_uid")
            not in {None, user.uid}
            or previous_company_data.get("owner_uid")
            not in {None, user.uid}
        ):
            raise HTTPException(
                status_code=404,
                detail="Company record not found.",
            )

        previously_verified = (
            previous_company_data.get("discovery_status")
            in verified_statuses
        )

        initial_status = (
            "verified_for_user"
            if previously_verified
            else "submitted_for_review"
        )

        # Create or refresh the private parent before ingesting roles.
        # This ensures the role adapter can validate company ownership.
        company_ref.set(
            {
                "name": payload.name.strip(),
                "proposed_canonical_key": company_key,
                "website": website,
                "website_domain": submitted_domain,
                "official_website": website,
                "careers_url": final_url,
                "careers_domain": final_domain,
                "ats": detected_ats,
                "owner_uid": user.uid,
                "discovered_by_uid": user.uid,
                "discovery_status": initial_status,
                "verification_level": (
                    previous_company_data.get("verification_level")
                    or "careers_page_reachable_ats_fingerprint_only"
                ),
                "submission_kind": (
                    previous_company_data.get("submission_kind")
                    or "candidate_company_discovery"
                ),
                "created_at": (
                    previous_company_data.get("created_at")
                    or stamp
                ),
                "last_scan_started_at": stamp,
                "updated_at": stamp,
            },
            merge=True,
        )

        # Merge duplicate submissions belonging to this candidate.
        for duplicate in matching_submissions:
            if duplicate.id == company_id:
                continue

            duplicate.reference.update({
                "discovery_status": "merged_into_verified"
                if previously_verified
                else "merged_into_submission",
                "merged_into_submission_id": company_id,
                "updated_at": stamp,
            })

        # ---------------------------------------------------------
        # 6. Initialize candidate-private vacancy ingestion
        # ---------------------------------------------------------

        adapter = CandidateCompanyDiscoveryAdapter(
            db,
            owner_uid=user.uid,
            company_id=company_id,
            company_name=payload.name,
        )

        # ---------------------------------------------------------
        # 7. Resolve and scan a known Greenhouse board
        # ---------------------------------------------------------

        greenhouse_collector_count = 0
        greenhouse_board = greenhouse_board_for_host(
            original_hostname
        )

        if greenhouse_board:
            # Record the ATS evidence explicitly. The company's custom
            # careers page may not expose its ATS vendor in its HTML.
            detected_ats = {
                "provider": "greenhouse",
                "confidence": "high",
                "evidence": (
                    "known_company_careers_to_public_greenhouse_board_mapping"
                ),
                "board_id": greenhouse_board,
            }

            try:
                collector_result = await greenhouse(
                    adapter,
                    [greenhouse_board],
                )

                greenhouse_collector_count = int(
                    collector_result or 0
                )

                log.info(
                    "Company Greenhouse board scan completed | "
                    "uid=%s | company=%s | host=%s | board=%s | "
                    "collector_count=%s | adapter_new=%s | "
                    "adapter_updated=%s",
                    user.uid,
                    payload.name,
                    original_hostname,
                    greenhouse_board,
                    greenhouse_collector_count,
                    adapter.stats.get("new", 0),
                    adapter.stats.get("updated", 0),
                )

            except Exception as exc:
                scan_errors.append(
                    "Greenhouse board discovery failed: "
                    f"{type(exc).__name__}: {str(exc)[:300]}"
                )

                log.exception(
                    "Company Greenhouse board scan failed | "
                    "uid=%s | company=%s | board=%s",
                    user.uid,
                    payload.name,
                    greenhouse_board,
                )

        # ---------------------------------------------------------
        # 8. Discover sitemap references
        # ---------------------------------------------------------

        origin = (
            f"{final_parsed.scheme}://"
            f"{final_parsed.netloc}"
        )

        robots_sitemaps = []

        try:
            robots_response = await _safe_career_get(
                f"{origin}/robots.txt"
            )

            for line in robots_response.text.splitlines():
                line = line.strip()

                if not line.lower().startswith("sitemap:"):
                    continue

                sitemap_url = line.split(":", 1)[1].strip()

                if not sitemap_url:
                    continue

                sitemap_parsed = urlparse(sitemap_url)

                if (
                    sitemap_parsed.scheme.lower() == "https"
                    and (
                        sitemap_parsed.hostname or ""
                    ).lower().rstrip(".") == original_hostname
                ):
                    robots_sitemaps.append(sitemap_url)

        except Exception as exc:
            log.info(
                "Company robots.txt sitemap discovery unavailable | "
                "company=%s | reason=%s",
                payload.name,
                str(exc)[:160],
            )

        conventional_sitemaps = [
            f"{origin}/sitemap.xml",
            f"{origin}/sitemap_index.xml",
        ]

        sitemap_candidates = list(
            dict.fromkeys(
                sitemap_urls
                + robots_sitemaps
                + conventional_sitemaps
            )
        )

        # ---------------------------------------------------------
        # 9. Parse bounded sitemap references
        # ---------------------------------------------------------

        sitemap_queue = sitemap_candidates[:10]
        processed_sitemaps = set()
        sitemap_discovered_urls = []

        while (
            sitemap_queue
            and len(processed_sitemaps) < 10
        ):
            sitemap_url = sitemap_queue.pop(0)

            if sitemap_url in processed_sitemaps:
                continue

            processed_sitemaps.add(sitemap_url)

            try:
                sitemap_parsed = urlparse(sitemap_url)

                if (
                    sitemap_parsed.scheme.lower() != "https"
                    or (
                        sitemap_parsed.hostname or ""
                    ).lower().rstrip(".") != original_hostname
                ):
                    continue

                if not await robots_ok(sitemap_url):
                    log.info(
                        "Sitemap skipped by robots.txt | "
                        "company=%s | sitemap=%s",
                        payload.name,
                        sitemap_url,
                    )
                    continue

                sitemap_response = await _safe_career_get(
                    sitemap_url
                )

                sitemap_result = parse_sitemap_xml(
                    sitemap_response.text,
                    str(sitemap_response.url),
                )

                sitemap_discovered_urls.extend(
                    sitemap_result.get("urls", [])
                )

                for nested_url in sitemap_result.get(
                    "nested_sitemaps",
                    [],
                ):
                    if (
                        nested_url not in processed_sitemaps
                        and nested_url not in sitemap_queue
                        and (
                            len(processed_sitemaps)
                            + len(sitemap_queue)
                        ) < 10
                    ):
                        sitemap_queue.append(nested_url)

            except Exception as exc:
                response_error = getattr(exc, "response", None)
                status_code = getattr(
                    response_error,
                    "status_code",
                    None,
                )

                # Missing optional sitemap files are normal.
                if status_code == 404:
                    log.info(
                        "Optional sitemap not found | "
                        "company=%s | sitemap=%s",
                        payload.name,
                        sitemap_url,
                    )
                    continue

                scan_errors.append(
                    "Sitemap processing failed for "
                    f"{sitemap_url}: {str(exc)[:180]}"
                )

                log.warning(
                    "Company sitemap processing failed | "
                    "company=%s | sitemap=%s",
                    payload.name,
                    sitemap_url,
                    exc_info=True,
                )

        sitemap_discovered_urls = list(
            dict.fromkeys(sitemap_discovered_urls)
        )

        # ---------------------------------------------------------
        # 10. Prepare pages for extraction
        # ---------------------------------------------------------

        candidate_page_urls = list(
            dict.fromkeys(
                career_urls + sitemap_discovered_urls
            )
        )

        pages_to_scan = [response]

        processed_page_urls = {
            final_url.rstrip("/")
        }

        # Inspect a bounded number of same-host pages.
        for candidate_url in candidate_page_urls[:10]:
            candidate_url = str(candidate_url).strip()
            normalized_url = candidate_url.rstrip("/")

            if normalized_url in processed_page_urls:
                continue

            processed_page_urls.add(normalized_url)

            try:
                candidate_parsed = urlparse(candidate_url)

                candidate_hostname = (
                    candidate_parsed.hostname or ""
                ).lower().rstrip(".")

                if (
                    candidate_parsed.scheme.lower() != "https"
                    or candidate_hostname != original_hostname
                ):
                    continue

                if not await robots_ok(candidate_url):
                    continue

                candidate_response = await _safe_career_get(
                    candidate_url
                )

                candidate_content_type = (
                    candidate_response.headers.get(
                        "content-type",
                        "",
                    ).lower()
                )

                if "text/html" not in candidate_content_type:
                    continue

                pages_to_scan.append(candidate_response)

            except Exception as exc:
                scan_errors.append(
                    "Career-page fetch failed for "
                    f"{candidate_url}: {str(exc)[:180]}"
                )

                log.warning(
                    "Company career-page fetch failed | "
                    "company=%s | url=%s",
                    payload.name,
                    candidate_url,
                    exc_info=True,
                )

        # ---------------------------------------------------------
        # 11. Extract structured vacancies and run ATS collectors
        # ---------------------------------------------------------

        all_job_postings = []
        detected_provider = str(
            detected_ats.get("provider") or "unknown"
        ).casefold()

        # The known-board collector has already run above.
        # Include its result in the aggregate ATS count.
        ats_new_opportunities = greenhouse_collector_count

        for page_response in pages_to_scan:
            page_url = str(page_response.url)

            try:
                page_parsed = parse_company_page(
                    page_response.text,
                    page_url,
                )

                page_ats = (
                    page_parsed.get("ats_detection") or {}
                )

                if (
                    isinstance(page_ats, dict)
                    and page_ats.get("provider")
                    and str(page_ats.get("provider")).casefold()
                    != "unknown"
                    and detected_provider == "unknown"
                ):
                    detected_ats = page_ats
                    detected_provider = str(
                        page_ats.get("provider")
                    ).casefold()

                all_job_postings.extend(
                    page_parsed.get("job_postings", []) or []
                )

                scan_watch = SimpleNamespace(
                    name=payload.name,
                    career_url=page_url,
                    last_scanned_at=None,
                    last_error="",
                )

                # Source collectors write through the private adapter.
                # They therefore save beneath this candidate's company.
                collector_result = await career_page(
                    adapter,
                    scan_watch,
                    response=page_response,
                    include_generic_links=False,
                )

                if isinstance(
                    collector_result,
                    (int, float),
                ):
                    ats_new_opportunities += int(
                        collector_result
                    )

                if scan_watch.last_error:
                    scan_errors.append(
                        f"ATS collection from {page_url}: "
                        f"{scan_watch.last_error}"
                    )

            except Exception as exc:
                scan_errors.append(
                    "Page extraction failed for "
                    f"{page_url}: {str(exc)[:180]}"
                )

                log.exception(
                    "Company vacancy extraction failed | "
                    "company=%s | url=%s",
                    payload.name,
                    page_url,
                )

        # ---------------------------------------------------------
        # 12. Deduplicate and ingest JSON-LD vacancies
        # ---------------------------------------------------------

        unique_postings = []
        seen_posting_urls = set()

        for job in all_job_postings:
            if not isinstance(job, dict):
                continue

            job_title = str(
                job.get("title") or ""
            ).strip()

            job_url = str(
                job.get("url") or ""
            ).strip()

            if not job_title or not job_url:
                continue

            try:
                job_url = _assert_public_https(
                    job_url
                ).geturl()

            except (ValueError, TypeError):
                continue

            canonical_job_url = job_url.split("#", 1)[0]

            if canonical_job_url in seen_posting_urls:
                continue

            seen_posting_urls.add(canonical_job_url)

            job["url"] = canonical_job_url
            job["title"] = job_title

            unique_postings.append(job)

        for job in unique_postings:
            try:
                locations = job.get("locations") or []

                if isinstance(locations, list):
                    location = ", ".join(
                        str(item).strip()
                        for item in locations
                        if item
                    )
                else:
                    location = str(locations or "")

                description = str(
                    job.get("description") or ""
                )

                metadata = []

                if job.get("employment_type"):
                    metadata.append(
                        "Employment type: "
                        + str(job["employment_type"])
                    )

                if job.get("valid_through"):
                    metadata.append(
                        "Valid through: "
                        + str(job["valid_through"])
                    )

                if metadata:
                    description = (
                        "\n".join(metadata)
                        + "\n\n"
                        + description
                    )

                adapter.ingest(
                    source="Company website structured data",
                    sid=job["url"],
                    company=job.get("company") or payload.name,
                    title=job["title"],
                    location=location or "Not specified",
                    description=description,
                    url=job["url"],
                    published=job.get("date_posted") or "",
                )

            except Exception as exc:
                scan_errors.append(
                    "Structured vacancy ingestion failed for "
                    f"{job.get('url')}: {str(exc)[:180]}"
                )

                log.exception(
                    "Private structured vacancy ingestion failed | "
                    "company=%s | url=%s",
                    payload.name,
                    job.get("url"),
                )

        # ---------------------------------------------------------
        # 13. Calculate actual candidate-private role statistics
        # ---------------------------------------------------------

        roles_discovered = adapter.stats["discovered"]
        new_roles = adapter.stats["new"]
        updated_roles = adapter.stats["updated"]
        rejected_roles = adapter.stats["rejected"]

        total_active_roles = adapter.count_active_roles()

        scan_errors = list(dict.fromkeys(scan_errors))

        if scan_errors:
            scan_status = "partial"
        elif roles_discovered:
            scan_status = "completed_with_results"
        else:
            scan_status = "completed_zero_results"

        # ---------------------------------------------------------
        # 14. Determine company-source verification status
        # ---------------------------------------------------------

        # Preserve ATS evidence established by the known-board mapping.
        # A page-level detector may replace it only when it provides
        # a concrete provider rather than "unknown".
        detected_provider = str(
            detected_ats.get("provider") or "unknown"
        ).casefold()

        ats_evidence = (
            detected_provider != "unknown"
        )

        structured_data_evidence = bool(
            unique_postings
        )

        career_path_evidence = bool(
            re.search(
                r"career|jobs?|vacanc|opportunit|all-jobs",
                final_parsed.path,
                re.IGNORECASE,
            )
        )

        source_confirmed = bool(
            ats_evidence
            or structured_data_evidence
            or career_urls
            or sitemap_discovered_urls
            or career_path_evidence
        )

        previous_status = (
            previous_company_data.get("discovery_status")
        )

        previously_verified = (
            previously_verified
            or previous_status in verified_statuses
        )

        verified_for_user = (
            source_confirmed or previously_verified
        )

        company_status = (
            "verified_for_user"
            if verified_for_user
            else "submitted_for_review"
        )

        verification_level = (
            "candidate_confirmed_public_careers_source"
            if verified_for_user
            else "careers_page_reachable_ats_fingerprint_only"
        )

        # ---------------------------------------------------------
        # 15. Update the candidate's private company record
        # ---------------------------------------------------------

        sid = str(uuid.uuid4())
        stamp = datetime.now(timezone.utc)

        roles_api_url = (
            f"/api/discovery/companies/{company_id}/roles"
        )

        roles_page_url = (
            f"/explore?view=company-roles&company_id={company_id}"
        )

        company_update = {
            "name": payload.name.strip(),
            "website": website,
            "website_domain": submitted_domain,
            "official_website": website,
            "careers_url": final_url,
            "careers_domain": final_domain,
            "ats": detected_ats,
            "owner_uid": user.uid,
            "discovered_by_uid": user.uid,
            "discovery_status": company_status,
            "verification_level": verification_level,
            "verification_evidence": {
                "method": "candidate_requested_company_scan",
                "source_confirmed": source_confirmed,
                "ats_detected": ats_evidence,
                "ats_provider": detected_provider,
                "greenhouse_board": greenhouse_board,
                "greenhouse_collector_count": (
                    greenhouse_collector_count
                ),
                "structured_data_found": len(unique_postings),
                "career_urls_found": len(career_urls),
                "sitemap_job_urls_found": len(
                    sitemap_discovered_urls
                ),
                "pages_scanned": len(pages_to_scan),
            },
            "last_scan_id": sid,
            "last_scan_status": scan_status,
            "last_scan_role_count": roles_discovered,
            "last_scan_new_count": new_roles,
            "last_scan_updated_count": updated_roles,
            "last_scan_rejected_count": rejected_roles,
            "role_count": total_active_roles,
            "roles_last_scanned_at": stamp,
            "roles_api_url": roles_api_url,
            "roles_page_url": roles_page_url,
            "last_checked_at": stamp,
            "updated_at": stamp,
        }

        if verified_for_user:
            company_update["verified_at"] = (
                previous_company_data.get("verified_at")
                or stamp
            )

        company_ref.set(
            company_update,
            merge=True,
        )

        # ---------------------------------------------------------
        # 16. Persist the private scan history
        # ---------------------------------------------------------

        result = {
            "id": sid,
            "company_id": company_id,
            "company_name": payload.name,
            "website": website,
            "website_url": website,
            "official_website": website,
            "final_url": final_url,
            "title": parsed.get("page_title"),
            "description": parsed.get("description"),
            "ats": detected_ats,
            "greenhouse_board": greenhouse_board,
            "greenhouse_collector_count": (
                greenhouse_collector_count
            ),
            "career_urls": career_urls,
            "sitemap_urls": sitemap_candidates,
            "discovered_urls": list(
                dict.fromkeys(
                    career_urls + sitemap_discovered_urls
                )
            ),
            "company_status": company_status,
            "discovery_status": company_status,
            "verification_level": verification_level,
            "scan_status": scan_status,
            "pages_scanned": len(pages_to_scan),
            "career_urls_found": len(career_urls),
            "sitemap_job_urls_found": len(
                sitemap_discovered_urls
            ),
            "job_postings_found": len(unique_postings),
            "roles_discovered": roles_discovered,
            "roles_new": new_roles,
            "roles_updated": updated_roles,
            "roles_rejected": rejected_roles,
            "role_count": total_active_roles,
            "total_active_roles": total_active_roles,
            "ats_new_opportunities": ats_new_opportunities,
            "structured_data_new_opportunities": max(
                0,
                new_roles - ats_new_opportunities,
            ),
            "new_opportunities": new_roles,
            "roles_api_url": roles_api_url,
            "roles_page_url": roles_page_url,
            "scan_errors": scan_errors[:30],
            "created_at": stamp,
            "scan_limits": scan_limits,
        }

        (
            db.collection("users")
            .document(user.uid)
            .collection("company_site_scans")
            .document(sid)
            .set(result)
        )

        log.info(
            "Candidate-private company scan completed | "
            "uid=%s | company_id=%s | company=%s | "
            "greenhouse_board=%s | greenhouse_count=%s | "
            "roles_discovered=%s | roles_new=%s | "
            "roles_updated=%s | status=%s",
            user.uid,
            company_id,
            payload.name,
            greenhouse_board,
            greenhouse_collector_count,
            roles_discovered,
            new_roles,
            updated_roles,
            scan_status,
        )

        return result

    except HTTPException:
        raise

    except QuotaExceeded as exc:
        log.warning(
            "Company scan quota exceeded | "
            "uid=%s | company=%s | website=%s",
            user.uid,
            payload.name,
            website,
        )

        raise HTTPException(
            status_code=402,
            detail=exc.detail(),
        ) from exc

    except ValueError as exc:
        log.warning(
            "Invalid company scan request | "
            "uid=%s | company=%s | website=%s | error=%s",
            user.uid,
            payload.name,
            website,
            str(exc),
        )

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        log.exception(
            "Unexpected candidate company scan failure | "
            "uid=%s | company=%s | website=%s | error_type=%s",
            user.uid,
            payload.name,
            website,
            type(exc).__name__,
        )

        raise HTTPException(
            status_code=502,
            detail="Company website could not be scanned safely.",
        ) from exc


# Candidate-facing company intelligence. These records are infrastructure for
# opportunity discovery, not employer accounts or an employer-facing product.


@router.get("/companies")
def company_intelligence_search(
    q: str | None = Query(None, max_length=120),
    country_code: str | None = Query(None, min_length=2, max_length=2),
    ats_provider: str | None = None,
    limit: int = Query(30, ge=1, le=100),
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Search verified employers belonging to the authenticated candidate."""

    query = (q or "").strip().casefold()

    verified_statuses = {
        "verified_for_user",
        "candidate_verified",
        "promoted_to_directory",
    }

    rows = []

    try:
        snapshots = (
            db.collection("candidate_source_submissions")
            .where("discovered_by_uid", "==", user.uid)
            .order_by("updated_at", direction="DESCENDING")
            .limit(300)
            .stream()
        )

        for snap in snapshots:
            data = snap.to_dict() or {}

            if data.get("discovery_status") not in verified_statuses:
                continue

            name = str(data.get("name") or "")
            domain = str(
                data.get("careers_domain")
                or data.get("website_domain")
                or ""
            )

            website = (
                data.get("website")
                or data.get("official_website")
                or data.get("careers_url")
            )

            ats_data = data.get("ats") or {}

            if not isinstance(ats_data, dict):
                ats_data = {"provider": str(ats_data)}

            if query and not (
                query in name.casefold()
                or query in domain.casefold()
                or query in str(website).casefold()
            ):
                continue

            if country_code:
                presence = [
                    str(item).upper()
                    for item in data.get("regional_presence", []) or []
                ]

                if country_code.upper() not in presence:
                    continue

            if (
                ats_provider
                and str(ats_data.get("provider") or "").casefold()
                != ats_provider.casefold()
            ):
                continue

            company_id = snap.id

            rows.append({
                "id": company_id,
                "name": name,
                "website": website,
                "website_url": website,
                "official_website": website,
                "career_url": data.get("careers_url"),
                "careers_url": data.get("careers_url"),
                "canonical_domain": domain,
                "website_domain": data.get("website_domain") or domain,
                "ats": ats_data,
                "identity_status": "verified_for_user",
                "identity_confidence": data.get("verification_level"),
                "regional_presence": data.get("regional_presence", []),
                "monitoring_status": data.get(
                    "monitoring_status",
                    "not_monitored",
                ),
                "last_observed_at": data.get("last_checked_at"),
                "observation_sources": ["candidate_scan"],
                "verification_evidence": data.get(
                    "verification_evidence",
                    {},
                ),
                "role_count": int(data.get("role_count", 0) or 0),
                "roles_last_scanned_at": data.get(
                    "roles_last_scanned_at"
                ),
                "roles_page_url": (
                    data.get("roles_page_url")
                    or (
                        "/explore?view=company-roles"
                        f"&company_id={company_id}"
                    )
                ),
                "roles_api_url": (
                    data.get("roles_api_url")
                    or f"/api/discovery/companies/{company_id}/roles"
                ),
            })

            if len(rows) >= limit:
                break

    except Exception as exc:
        log.exception(
            "Candidate company search failed | uid=%s",
            user.uid,
        )

        raise HTTPException(
            503,
            "Company intelligence registry unavailable",
        ) from exc

    return {
        "companies": rows,
        "count": len(rows),
        "query_mode": "candidate_private_company_registry_v2",
    }


@router.get("/companies/{company_id}")
def company_intelligence_detail(
    company_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Return verified employer intelligence owned by this candidate."""

    ref = (
        db.collection("candidate_source_submissions")
        .document(company_id)
    )

    snapshot = ref.get()

    if not snapshot.exists:
        raise HTTPException(404, "Company record not found")

    data = snapshot.to_dict() or {}

    owners = {
        str(value)
        for value in (
            data.get("owner_uid"),
            data.get("discovered_by_uid"),
        )
        if value
    }

    verified_statuses = {
        "verified_for_user",
        "candidate_verified",
        "promoted_to_directory",
    }

    if (
        not owners
        or owners != {user.uid}
        or data.get("discovery_status") not in verified_statuses
    ):
        raise HTTPException(404, "Company record not found")

    website = (
        data.get("website")
        or data.get("official_website")
        or data.get("careers_url")
    )

    return {
        "id": snapshot.id,
        "name": data.get("name"),
        "website": website,
        "website_url": website,
        "official_website": website,
        "career_url": data.get("careers_url"),
        "careers_url": data.get("careers_url"),
        "canonical_domain": (
            data.get("careers_domain")
            or data.get("website_domain")
        ),
        "ats": data.get("ats"),
        "identity_status": "verified_for_user",
        "identity_confidence": data.get("verification_level"),
        "verification_evidence": data.get(
            "verification_evidence",
            {},
        ),
        "regional_presence": data.get("regional_presence", []),
        "monitoring_status": data.get(
            "monitoring_status",
            "not_monitored",
        ),
        "last_observed_at": data.get("last_checked_at"),
        "observation_sources": ["candidate_scan"],
        "role_count": int(data.get("role_count", 0) or 0),
        "roles_last_scanned_at": data.get(
            "roles_last_scanned_at"
        ),
        "roles_page_url": (
            data.get("roles_page_url")
            or (
                "/explore?view=company-roles"
                f"&company_id={snapshot.id}"
            )
        ),
        "roles_api_url": (
            data.get("roles_api_url")
            or f"/api/discovery/companies/{snapshot.id}/roles"
        ),
        "last_scan_status": data.get("last_scan_status"),
        "last_scan_role_count": data.get("last_scan_role_count", 0),
        "last_scan_new_count": data.get("last_scan_new_count", 0),
    }


@router.get("/companies/{company_id}/roles")
def candidate_company_roles(
    company_id: str,
    limit: int = Query(50, ge=1, le=100),
    q: str | None = Query(None, max_length=120),
    include_inactive: bool = False,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """List vacancies discovered from one candidate-owned company."""

    company_ref = (
        db.collection("candidate_source_submissions")
        .document(company_id)
    )

    company_snapshot = company_ref.get()

    if not company_snapshot.exists:
        raise HTTPException(404, "Company not found")

    company = company_snapshot.to_dict() or {}

    owners = {
        str(value)
        for value in (
            company.get("owner_uid"),
            company.get("discovered_by_uid"),
        )
        if value
    }

    if not owners or owners != {user.uid}:
        raise HTTPException(404, "Company not found")

    query = (q or "").strip().casefold()

    try:
        snapshots = (
            company_ref.collection("roles")
            .order_by(
                "last_seen_at",
                direction="DESCENDING",
            )
            .limit(500)
            .stream()
        )

        roles = []

        for snapshot in snapshots:
            row = snapshot.to_dict() or {}

            if row.get("owner_uid") != user.uid:
                continue

            if (
                not include_inactive
                and not row.get("active", True)
            ):
                continue

            if query:
                searchable = " ".join(
                    str(row.get(field) or "")
                    for field in (
                        "title",
                        "company",
                        "location",
                        "description",
                        "source",
                    )
                ).casefold()

                if query not in searchable:
                    continue

            roles.append({
                "id": snapshot.id,
                **row,
            })

            if len(roles) >= limit:
                break

        website = (
            company.get("website")
            or company.get("official_website")
            or company.get("careers_url")
        )

        return {
            "company": {
                "id": company_id,
                "name": company.get("name"),
                "website": website,
                "careers_url": company.get("careers_url"),
                "ats": company.get("ats"),
                "discovery_status": company.get("discovery_status"),
                "verification_level": company.get(
                    "verification_level"
                ),
                "last_scanned_at": company.get(
                    "roles_last_scanned_at"
                ),
                "role_count": company.get("role_count", 0),
                "roles_page_url": (
                    company.get("roles_page_url")
                    or (
                        "/explore?view=company-roles"
                        f"&company_id={company_id}"
                    )
                ),
            },
            "roles": roles,
            "count": len(roles),
            "total_active": company.get("role_count", 0),
            "last_scan": {
                "status": company.get("last_scan_status"),
                "discovered": company.get("last_scan_role_count", 0),
                "new": company.get("last_scan_new_count", 0),
                "at": company.get("roles_last_scanned_at"),
            },
            "query": q,
        }

    except HTTPException:
        raise

    except Exception as exc:
        log.exception(
            "Candidate company role search failed | "
            "uid=%s | company_id=%s",
            user.uid,
            company_id,
        )

        raise HTTPException(
            503,
            "Company vacancies are temporarily unavailable",
        ) from exc


@router.get("/companies/{company_id}/roles/{role_id}")
def candidate_company_role_detail(
    company_id: str,
    role_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Retrieve one vacancy from a candidate-owned company."""

    company_ref = (
        db.collection("candidate_source_submissions")
        .document(company_id)
    )

    company_snapshot = company_ref.get()

    if not company_snapshot.exists:
        raise HTTPException(404, "Company not found")

    company = company_snapshot.to_dict() or {}

    owners = {
        str(value)
        for value in (
            company.get("owner_uid"),
            company.get("discovered_by_uid"),
        )
        if value
    }

    if not owners or owners != {user.uid}:
        raise HTTPException(404, "Company not found")

    role_snapshot = (
        company_ref.collection("roles")
        .document(role_id)
        .get()
    )

    if not role_snapshot.exists:
        raise HTTPException(404, "Vacancy not found")

    role = role_snapshot.to_dict() or {}

    if role.get("owner_uid") != user.uid:
        raise HTTPException(404, "Vacancy not found")

    if not role.get("active", True):
        raise HTTPException(410, "This vacancy is no longer active")

    return {
        "id": role_snapshot.id,
        **role,
        "company": {
            "id": company_id,
            "name": company.get("name"),
            "website": (
                company.get("website")
                or company.get("official_website")
            ),
            "careers_url": company.get("careers_url"),
        },
    }


@router.get("/companies/coverage/summary")
def company_intelligence_coverage(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    try:
        companies = [
            snap.to_dict() or {}
            for snap in db.collection("companies").limit(300).stream()
        ]

        vacancies = [
            snap.to_dict() or {}
            for snap in db.collection("opportunities").limit(300).stream()
        ]

        return coverage_summary(companies, vacancies)

    except Exception as exc:
        raise HTTPException(
            503,
            "Company intelligence coverage unavailable",
        ) from exc


# Candidate-controlled public opportunity links. Tokens are high-entropy, stored hashed,
# revocable, and expose only the public vacancy record (never candidate fit/profile data).


@router.post("/opportunities/{opportunity_id}/share")
def create_opportunity_share(
    opportunity_id: str,
    payload: OpportunitySharePayload,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    row = SharedOpportunityStore(db).get_opportunity(opportunity_id)

    if not row or not row.get("active", True):
        raise HTTPException(404, "Active opportunity not found")

    # Share links are an active-object entitlement. Expired and revoked links
    # are excluded from the active count by BillingService.
    try:
        BillingService(db).check_capacity(
            user.uid,
            "share_links",
        )
    except QuotaExceeded as exc:
        raise HTTPException(402, detail=exc.detail()) from exc

    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()

    stamp = datetime.now(timezone.utc)
    expires = stamp + timedelta(days=payload.expires_in_days)

    (
        db.collection("opportunity_share_links")
        .document(digest)
        .create(
            {
                "opportunity_id": opportunity_id,
                "owner_uid": user.uid,
                "created_at": stamp,
                "expires_at": expires,
                "revoked_at": None,
                "access_count": 0,
            }
        )
    )

    return {
        "share_id": digest,
        "share_url": "/s/" + token,
        "expires_at": expires.isoformat(),
        "visibility": "public_opportunity_record_only",
    }


@router.delete("/opportunities/{opportunity_id}/share/{token}")
def revoke_opportunity_share(
    opportunity_id: str,
    token: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    digest = hashlib.sha256(token.encode()).hexdigest()

    ref = (
        db.collection("opportunity_share_links")
        .document(digest)
    )
    snap = ref.get()
    data = snap.to_dict() or {}

    if (
        not snap.exists
        or data.get("owner_uid") != user.uid
        or data.get("opportunity_id") != opportunity_id
    ):
        raise HTTPException(404, "Share link not found")

    ref.update(
        {
            "revoked_at": datetime.now(timezone.utc),
        }
    )

    return {"revoked": True}


@router.get("/share-links")
def list_opportunity_share_links(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    rows = []

    for snap in (
        db.collection("opportunity_share_links")
        .where("owner_uid", "==", user.uid)
        .limit(200)
        .stream()
    ):
        row = snap.to_dict() or {}

        rows.append(
            {
                "id": snap.id,
                "opportunity_id": row.get("opportunity_id"),
                "created_at": row.get("created_at"),
                "expires_at": row.get("expires_at"),
                "revoked": bool(row.get("revoked_at")),
                "access_count": int(row.get("access_count", 0)),
            }
        )

    rows.sort(
        key=lambda item: str(item.get("created_at") or ""),
        reverse=True,
    )

    return {"share_links": rows}


@router.delete("/share-links/{share_id}")
def revoke_opportunity_share_by_id(
    share_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    if not re.fullmatch(r"[a-f0-9]{64}", share_id):
        raise HTTPException(404, "Share link not found")

    ref = (
        db.collection("opportunity_share_links")
        .document(share_id)
    )
    snap = ref.get()
    row = snap.to_dict() or {}

    if not snap.exists or row.get("owner_uid") != user.uid:
        raise HTTPException(404, "Share link not found")

    ref.update(
        {
            "revoked_at": datetime.now(timezone.utc),
        }
    )

    return {
        "revoked": True,
        "share_id": share_id,
    }


@router.post("/share/{token}/apply")
def apply_from_opportunity_share(
    token: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Create or resume the authenticated candidate's application from a public share."""

    if (
        not isinstance(token, str)
        or len(token) > 160
        or not re.fullmatch(r"[A-Za-z0-9_-]{32,160}", token)
    ):
        raise HTTPException(404, "Opportunity link not found")

    digest = hashlib.sha256(token.encode()).hexdigest()

    snap = (
        db.collection("opportunity_share_links")
        .document(digest)
        .get()
    )

    if not snap.exists:
        raise HTTPException(404, "Opportunity link not found")

    share = snap.to_dict() or {}
    now = datetime.now(timezone.utc)
    expires = share.get("expires_at")

    if share.get("revoked_at") or not expires or expires <= now:
        raise HTTPException(
            410,
            "This opportunity link has expired or was revoked",
        )

    opportunity_id = str(share.get("opportunity_id") or "")
    opportunity = SharedOpportunityStore(db).get_opportunity(
        opportunity_id
    )

    if not opportunity or not opportunity.get("active", True):
        raise HTTPException(
            410,
            "This opportunity is no longer available",
        )

    # A deterministic per-candidate/per-opportunity ID makes retries idempotent.
    application_id = hashlib.sha256(
        (user.uid + "\0" + opportunity_id).encode()
    ).hexdigest()[:40]

    repo = CandidateDomainStore(db, user.uid)

    # Resume a pre-existing application created through the ordinary workspace
    # flow before falling back to the deterministic ID used for new share starts.
    try:
        prior = (
            db.collection("users")
            .document(user.uid)
            .collection("applications")
            .where("opportunity_id", "==", opportunity_id)
            .limit(10)
            .stream()
        )

        for prior_snap in prior:
            prior_data = prior_snap.to_dict() or {}

            if prior_data.get("owner_uid") == user.uid:
                prior_id = prior_snap.id

                return {
                    "application_id": prior_id,
                    "created": False,
                    "resumed": True,
                    "opportunity_id": opportunity_id,
                    "studio_url": f"/applications/{prior_id}/studio",
                }

    except Exception:
        # The deterministic document key below still prevents duplicate starts
        # for the share-driven path if the lookup index is temporarily unavailable.
        pass

    existing = repo.get("applications", application_id)

    if existing:
        return {
            "application_id": application_id,
            "created": False,
            "resumed": True,
            "opportunity_id": opportunity_id,
            "studio_url": f"/applications/{application_id}/studio",
        }

    content = {
        "opportunity_snapshot": {
            "id": opportunity_id,
            "hash": opportunity.get("content_hash"),
            "title": opportunity.get("title"),
            "employer": opportunity.get("company"),
            "url": opportunity.get("url"),
        },
        "application_origin": {
            "channel": "vardinal_share",
            "share_id": digest,
            "recorded_at": now.isoformat(),
        },
        "recipient": "",
    }

    payload = {
        "opportunity_id": opportunity_id,
        "title": opportunity.get("title", ""),
        "employer": opportunity.get("company", ""),
        "recipient": "",
        "content": content,
    }

    try:
        created = repo.create_application(
            payload,
            document_id=application_id,
        )

        return {
            "application_id": created["id"],
            "created": True,
            "resumed": False,
            "opportunity_id": opportunity_id,
            "studio_url": f"/applications/{application_id}/studio",
        }

    except Exception:
        # Concurrent requests may race on the deterministic document ID. Read the
        # winning application; never create a second application for the same role.
        existing = repo.get("applications", application_id)

        if existing:
            return {
                "application_id": application_id,
                "created": False,
                "resumed": True,
                "opportunity_id": opportunity_id,
                "studio_url": f"/applications/{application_id}/studio",
            }

        raise HTTPException(
            503,
            "Unable to initialize the application. Please try again.",
        )
