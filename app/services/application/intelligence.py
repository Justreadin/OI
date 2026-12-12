"""Deterministic Application Intelligence planning primitives.

This module never invents employer instructions or candidate facts. It records
explicit inputs separately from classification inferences.

All classifications are derived from supplied evidence and must be treated
as suggestions until confirmed by the candidate.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse


PROCESS_TYPES = {
    "direct_email",
    "employer_portal",
    "ats_portal",
    "external_platform",
    "email_and_portal",
    "multiple_alternatives",
    "manual_external",
    "unknown",
}

CONFIDENCE = {
    "confirmed",
    "strongly_inferred",
    "uncertain",
    "conflicting",
    "unknown",
}

RESOLUTION_STATES = {
    "unresolved",
    "resolving",
    "resolved",
    "partially_resolved",
    "ambiguous",
    "inaccessible",
    "expired",
    "manually_provided",
}

DESTINATION_KINDS = {
    "direct_email",
    "employer_portal",
    "ats_portal",
    "external_platform",
    "unknown",
}

ATS_HOSTS = {
    "greenhouse": (
        "greenhouse.io",
        "boards.greenhouse.io",
        "job-boards.greenhouse.io",
    ),
    "lever": (
        "lever.co",
        "jobs.lever.co",
    ),
    "ashby": (
        "ashbyhq.com",
        "jobs.ashbyhq.com",
    ),
    "workday": (
        "myworkdayjobs.com",
        "workday.com",
    ),
    "smartrecruiters": ("smartrecruiters.com",),
    "icims": ("icims.com",),
    "taleo": ("taleo.net",),
    "successfactors": ("successfactors.com",),
    "workable": ("workable.com",),
    "recruitee": ("recruitee.com",),
    "bamboohr": ("bamboohr.com",),
    "jazzhr": (
        "jazz.co",
        "applytojob.com",
    ),
}

EMAIL_PATTERN = re.compile(
    r"(?<![\w.+-])"
    r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}"
    r"(?![\w.-])"
)

EMAIL_FULL_PATTERN = re.compile(
    r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$"
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _as_dict(value: Any) -> dict:
    """Normalize dictionaries and Pydantic-style objects."""
    if isinstance(value, dict):
        return dict(value)

    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        result = model_dump()
        return result if isinstance(result, dict) else {}

    dict_method = getattr(value, "dict", None)
    if callable(dict_method):
        result = dict_method()
        return result if isinstance(result, dict) else {}

    return {}


def _normalise_destinations(destinations: Any) -> list[dict]:
    """Normalize destination objects and their flag naming conventions."""
    normalized = []

    for raw in destinations or []:
        item = _as_dict(raw)
        if not item:
            continue

        kind = str(item.get("kind") or "unknown").strip().lower()
        if kind not in DESTINATION_KINDS:
            kind = "unknown"

        # Support both the API model's field names and legacy internal names.
        is_alternative = bool(
            item.get("is_alternative", item.get("alternative", False))
        )
        is_required = bool(
            item.get("is_required", item.get("required", False))
        )
        is_selected = bool(
            item.get("is_selected", item.get("selected", False))
        )

        item["kind"] = kind
        item["is_alternative"] = is_alternative
        item["is_required"] = is_required
        item["is_selected"] = is_selected

        item["url"] = str(item.get("url") or "").strip()
        item["recipient_email"] = str(
            item.get("recipient_email") or ""
        ).strip()

        normalized.append(item)

    return normalized


def _normalise_url(url: str | None) -> str | None:
    """Return a safe canonical HTTPS URL, or None when invalid."""
    value = str(url or "").strip()
    if not value:
        return None

    try:
        parsed = urlparse(value)
        hostname = parsed.hostname
        port = parsed.port
    except (TypeError, ValueError):
        return None

    if parsed.scheme.lower() != "https":
        return None

    if not hostname:
        return None

    # Reject embedded credentials and malformed authority components.
    if parsed.username is not None or parsed.password is not None:
        return None

    hostname = hostname.lower().rstrip(".")

    if not hostname or any(char.isspace() for char in hostname):
        return None

    if port not in (None, 443):
        authority = f"{hostname}:{port}"
    else:
        authority = hostname

    path = parsed.path or "/"

    return parsed._replace(
        scheme="https",
        netloc=authority,
        path=path,
        fragment="",
    ).geturl()


def _normalise_email(email: str | None) -> str | None:
    value = str(email or "").strip()

    if not value or not EMAIL_FULL_PATTERN.fullmatch(value):
        return None

    return value


def detect_ats(url: str | None) -> str | None:
    """Identify a known ATS from a supplied URL hostname."""
    try:
        host = (urlparse(url or "").hostname or "").lower().rstrip(".")
    except (TypeError, ValueError):
        return None

    for vendor, hosts in ATS_HOSTS.items():
        if any(host == item or host.endswith("." + item) for item in hosts):
            return vendor

    return None


def extract_email_addresses(text: str) -> list[str]:
    """Extract distinct email candidates from supplied text."""
    found = EMAIL_PATTERN.findall(text or "")
    return sorted({email.strip() for email in found})


def classify_process(
    opportunity: dict,
    instructions: str,
    destinations: list[dict],
) -> dict:
    """Classify the application process from supplied evidence."""
    opportunity = _as_dict(opportunity)
    destinations = _normalise_destinations(destinations)

    text = " ".join(
        [
            str(opportunity.get("application_instructions") or ""),
            str(opportunity.get("description") or ""),
            str(instructions or ""),
        ]
    )

    emails = extract_email_addresses(text)

    portal_words = bool(
        re.search(
            r"\b(apply|application form|careers portal|online application|"
            r"submit your application)\b",
            text,
            re.I,
        )
    )

    email_words = bool(
        re.search(
            r"\b(send|email|e-mail)\b.{0,100}"
            r"\b(cv|resume|application|cover letter)\b"
            r"|\bapplications?@[\w.-]+",
            text,
            re.I,
        )
    )

    kinds = {
        item.get("kind")
        for item in destinations
        if item.get("kind") and item.get("kind") != "unknown"
    }

    ats_urls = [
        item.get("url")
        for item in destinations
        if item.get("url") and detect_ats(item.get("url"))
    ]

    alternatives = [
        item for item in destinations
        if item.get("is_alternative")
    ]

    if len(destinations) > 1 and alternatives:
        method, confidence = "multiple_alternatives", "confirmed"

    elif "direct_email" in kinds and (
        {"ats_portal", "employer_portal", "external_platform"} & kinds
    ):
        method, confidence = "email_and_portal", "confirmed"

    elif "direct_email" in kinds or (emails and email_words):
        method = "direct_email"
        confidence = (
            "confirmed"
            if "direct_email" in kinds
            else "strongly_inferred"
        )

    elif "ats_portal" in kinds or ats_urls:
        method = "ats_portal"
        confidence = (
            "confirmed"
            if "ats_portal" in kinds
            else "strongly_inferred"
        )

    elif "external_platform" in kinds:
        method, confidence = "external_platform", "confirmed"

    elif "employer_portal" in kinds or portal_words:
        method = "employer_portal"
        confidence = (
            "confirmed"
            if "employer_portal" in kinds
            else "uncertain"
        )

    elif re.search(r"\b(email|send your application)\b", text, re.I):
        method, confidence = "direct_email", "uncertain"

    else:
        method, confidence = "unknown", "unknown"

    evidence = []

    if emails:
        evidence.append(
            {
                "type": "email_addresses_found",
                "values": emails,
                "source": "supplied_opportunity_and_instructions",
            }
        )

    if ats_urls:
        evidence.append(
            {
                "type": "ats_url",
                "values": ats_urls,
                "source": "destination_url",
            }
        )

    if text.strip():
        evidence.append(
            {
                "type": "instruction_text",
                "excerpt": text[:1200],
                "source": "supplied_opportunity_and_instructions",
            }
        )

    return {
        "method": method,
        "confidence": confidence,
        "evidence": evidence,
        "recipient_candidates": emails,
        "classified_at": now_iso(),
        "requires_candidate_confirmation": confidence
        in {"uncertain", "conflicting", "unknown"},
    }


def resolve_destinations(
    destinations: list[dict],
    selected_url: str | None = None,
) -> dict:
    """Validate and resolve candidate-supplied application destinations."""
    destinations = _normalise_destinations(destinations)
    candidates = []

    selected_canonical_url = _normalise_url(selected_url)

    for item in destinations:
        if item.get("kind") == "direct_email":
            recipient = _normalise_email(item.get("recipient_email"))

            if recipient:
                candidates.append(
                    {
                        **item,
                        "url": None,
                        "recipient_email": recipient,
                        "ats": None,
                    }
                )

            continue

        canonical_url = _normalise_url(item.get("url"))
        if not canonical_url:
            continue

        candidates.append(
            {
                **item,
                "url": canonical_url,
                "ats": detect_ats(canonical_url),
            }
        )

    # Deduplicate while preserving the first occurrence.
    unique = {}

    for item in candidates:
        key = (
            item.get("url")
            or "mailto:" + str(item.get("recipient_email") or "").lower()
        )
        unique.setdefault(key, item)

    candidates = list(unique.values())

    selected = None

    if selected_canonical_url:
        selected = next(
            (
                item
                for item in candidates
                if item.get("url") == selected_canonical_url
            ),
            None,
        )

    if selected is None:
        selected = next(
            (item for item in candidates if item.get("is_selected")),
            None,
        )

    if selected:
        state = (
            "manually_provided"
            if selected.get("source") == "candidate_supplied"
            else "resolved"
        )

    elif len(candidates) == 1:
        selected = candidates[0]
        state = (
            "manually_provided"
            if selected.get("source") == "candidate_supplied"
            else "resolved"
        )

    elif len(candidates) > 1 and all(
        item.get("is_required") for item in candidates
    ):
        selected = None
        state = "resolved"

    elif len(candidates) > 1:
        selected = None
        state = "ambiguous"

    else:
        state = "unresolved"

    return {
        "state": state,
        "selected": selected,
        "candidates": candidates,
        "resolved_at": now_iso() if selected else None,
        "evidence": selected.get("evidence", "") if selected else "",
    }


def extract_requirements(
    opportunity: dict,
    instructions: str,
    process: dict,
    form_inspected: bool,
    screening_questions_discovered: bool,
) -> list[dict]:
    """Extract tentative application requirements from supplied text."""
    opportunity = _as_dict(opportunity)

    text = " ".join(
        [
            str(opportunity.get("application_instructions") or ""),
            str(opportunity.get("description") or ""),
            str(instructions or ""),
        ]
    )

    rows = []

    def add(
        key: str,
        label: str,
        category: str,
        workspace: str,
        evidence: str = "",
    ):
        rows.append(
            {
                "id": key,
                "key": key,
                "label": label,
                "classification": category,
                "status": (
                    "not_started"
                    if category
                    in {
                        "employer_required",
                        "employer_optional",
                        "vardinal_recommended",
                    }
                    else "not_applicable"
                ),
                "workspace": workspace,
                "evidence": evidence,
            }
        )

    if re.search(r"\b(cv|resume|curriculum vitae)\b", text, re.I):
        required_cv = bool(
            re.search(
                r"\b(send|attach|include|submit|provide)\b.{0,80}"
                r"\b(cv|resume|curriculum vitae)\b"
                r"|\b(required|must)\b.{0,50}\b(cv|resume)\b"
                r"|\b(cv|resume)\b.{0,50}\b(required|must)\b",
                text,
                re.I,
            )
        )

        optional_cv = bool(
            re.search(
                r"\b(optional|if available|if applicable)\b.{0,50}"
                r"\b(cv|resume)\b"
                r"|\b(cv|resume)\b.{0,50}"
                r"\b(optional|if available)\b",
                text,
                re.I,
            )
        )

        category = (
            "employer_required"
            if required_cv
            else "employer_optional"
            if optional_cv
            else "unknown"
        )

        add(
            "cv",
            "CV / Resume",
            category,
            "application_materials",
            "Mentioned in supplied instructions",
        )

    if re.search(r"\bcover letter\b", text, re.I):
        required = bool(
            re.search(
                r"\b(send|attach|include|submit|provide|must)\b.{0,80}"
                r"\bcover letter\b"
                r"|\bcover letter\b.{0,50}\b(required|must)\b",
                text,
                re.I,
            )
        )

        optional = bool(
            re.search(
                r"\b(optional|if available|if applicable)\b.{0,50}"
                r"\bcover letter\b"
                r"|\bcover letter\b.{0,50}"
                r"\b(optional|if available)\b",
                text,
                re.I,
            )
        )

        category = (
            "employer_required"
            if required
            else "employer_optional"
            if optional
            else "unknown"
        )

        add(
            "cover_letter",
            "Cover letter",
            category,
            "application_materials",
            "Mentioned in supplied instructions",
        )

    material_patterns = [
        ("portfolio", "Portfolio", r"\bportfolio\b"),
        (
            "writing_sample",
            "Work sample",
            r"\bwork sample|writing sample\b",
        ),
        ("transcript", "Academic transcript", r"\btranscript\b"),
        ("certificate", "Certificate", r"\bcertificate\b"),
    ]

    for key, label, pattern in material_patterns:
        if re.search(pattern, text, re.I):
            add(
                key,
                label,
                "unknown",
                "application_materials",
                "Mentioned; requirement strength needs confirmation",
            )

    method = process.get("method")

    if method in {"direct_email", "email_and_portal"}:
        add(
            "application_email",
            "Application email",
            "employer_required",
            "correspondence",
            "Application process classification",
        )

    if method in {
        "employer_portal",
        "ats_portal",
        "external_platform",
        "email_and_portal",
    }:
        add(
            "application_form",
            "Online application form",
            "employer_required",
            "application_form",
            "Resolved or inferred portal process",
        )

    if form_inspected:
        add(
            "form_fields",
            "Application form fields",
            "employer_required",
            "application_form",
            "Form inspection supplied",
        )

    if screening_questions_discovered:
        add(
            "screening_questions",
            "Screening questions",
            "employer_required",
            "screening_questions",
            "Questions discovered in supplied form",
        )

    if not rows:
        add(
            "confirm_requirements",
            "Confirm application requirements",
            "unknown",
            "overview",
            "Insufficient explicit application instructions",
        )

    return rows


def build_application_plan(
    opportunity: dict,
    instructions: str,
    destinations: list[dict],
    selected_destination_url: str | None = None,
    form_inspected: bool = False,
    screening_questions_discovered: bool = False,
) -> dict:
    """Build an adaptive Application Studio plan."""
    opportunity = _as_dict(opportunity)
    destinations = _normalise_destinations(destinations)

    resolution = resolve_destinations(
        destinations,
        selected_destination_url,
    )

    process = classify_process(
        opportunity,
        instructions,
        resolution["candidates"],
    )

    if resolution["state"] == "ambiguous":
        process["confidence"] = "conflicting"
        process["requires_candidate_confirmation"] = True

    requirements = extract_requirements(
        opportunity,
        instructions,
        process,
        form_inspected,
        screening_questions_discovered,
    )

    active = {
        "overview",
        "review_approval",
        "submission_tracking",
    }

    for requirement in requirements:
        if requirement.get("classification") in {
            "employer_required",
            "employer_optional",
            "vardinal_recommended",
        }:
            active.add(requirement["workspace"])

    method = process["method"]

    if method in {"direct_email", "email_and_portal"}:
        active.add("correspondence")
        active.add("application_materials")

    if method in {
        "employer_portal",
        "ats_portal",
        "external_platform",
        "email_and_portal",
    }:
        active.add("application_form")

    if screening_questions_discovered:
        active.add("screening_questions")

    common_tail = [
        "review_approval",
        "submission_tracking",
    ]

    if method == "direct_email":
        order = [
            "overview",
            "application_materials",
            "correspondence",
            *common_tail,
            "screening_questions",
            "application_form",
        ]

    elif method in {
        "ats_portal",
        "employer_portal",
        "external_platform",
    }:
        order = [
            "overview",
            "application_materials",
            "screening_questions",
            "application_form",
            *common_tail,
            "correspondence",
        ]

    elif method == "email_and_portal":
        order = [
            "overview",
            "application_materials",
            "screening_questions",
            "application_form",
            "correspondence",
            *common_tail,
        ]

    else:
        order = [
            "overview",
            "application_materials",
            "screening_questions",
            "application_form",
            "correspondence",
            *common_tail,
        ]

    labels = {
        "overview": "Overview",
        "application_materials": "Application Materials",
        "screening_questions": "Screening Questions",
        "application_form": "Application Form",
        "correspondence": "Correspondence",
        "review_approval": "Review & Approval",
        "submission_tracking": "Submission & Tracking",
    }

    workspace_rows = []

    for position, key in enumerate(order):
        relevant = key in active

        if relevant and position < 4:
            priority = "primary"
        elif relevant:
            priority = "secondary"
        else:
            priority = "available"

        if relevant and key in {
            "application_form",
            "correspondence",
        }:
            reason = "Required by the classified application process"
        elif relevant:
            reason = "Supported by extracted employer requirements"
        else:
            reason = "Available if new information makes it relevant"

        workspace_rows.append(
            {
                "key": key,
                "label": labels[key],
                "relevant": relevant,
                "priority": priority,
                "rank": position + 1,
                "reason": reason,
                "accessible": True,
            }
        )

    first_action = next(
        (
            row["key"]
            for row in workspace_rows
            if row["relevant"]
            and row["key"]
            not in {
                "overview",
                "review_approval",
                "submission_tracking",
            }
        ),
        "overview",
    )

    configuration = {
        "mode": "job_adaptive",
        "process_type": method,
        "ordered_workspaces": [
            row["key"] for row in workspace_rows
        ],
        "active_workspaces": [
            row["key"]
            for row in workspace_rows
            if row["relevant"]
        ],
        "recommended_entry_workspace": first_action,
        "all_workspaces_accessible": True,
        "recomputed_from": [
            "destination_resolution",
            "process_classification",
            "employer_requirements",
            "form_inspection",
            "screening_discovery",
        ],
    }

    return {
        "schema_version": 1,
        "generated_at": now_iso(),
        "opportunity": {
            "title": opportunity.get("title", ""),
            "employer": (
                opportunity.get("employer")
                or opportunity.get("company", "")
            ),
            "original_listing_url": (
                opportunity.get("original_listing_url")
                or opportunity.get("url", "")
            ),
            "employer_careers_url": opportunity.get(
                "employer_careers_url",
                "",
            ),
        },
        "destination_resolution": resolution,
        "process_classification": process,
        "requirements": requirements,
        "workspaces": workspace_rows,
        "studio_configuration": configuration,
        "execution": {
            "preference": "manual",
            "available_preferences": [
                "manual",
                "ai_assisted",
                "hybrid",
                "delegated",
            ],
            "authority": "none",
            "delegated_submission_supported": False,
            "delegated_submission_note": (
                "No verified final-submit adapter is configured. "
                "Candidate submission remains required unless a "
                "supported adapter is separately enabled."
            ),
        },
        "recommended_next_actions": [
            {
                "key": "confirm_destination",
                "label": "Confirm the application destination",
                "reason": "The destination is not uniquely resolved.",
            }
            if resolution["state"] in {"unresolved", "ambiguous"}
            else {
                "key": "review_requirements",
                "label": "Review identified application requirements",
                "reason": (
                    "Confirm that the extracted requirements reflect "
                    "the employer's instructions."
                ),
            }
        ],
    }


# ---------------------------------------------------------------------------
# Candidate profile and evidence integration
# ---------------------------------------------------------------------------

def build_professional_record_context(
    profile_records: list[dict],
    selected_cv_text: str = "",
) -> dict:
    """Build bounded context from published candidate-owned records.

    Draft records are deliberately excluded from canonical facts.
    Uploaded CV text is retained as reference material, not verified fact.
    """
    allowed_types = {
        "identity",
        "summary",
        "experience",
        "achievement",
        "project",
        "education",
        "evidence",
    }

    facts = []
    sources = []

    for raw_record in profile_records or []:
        record = _as_dict(raw_record)

        if record.get("record_type") not in allowed_types:
            continue

        version = record.get("current_version") or {}

        if version.get("state") != "published":
            continue

        content = version.get("content") or {}
        if not content:
            continue

        sources.append(
            {
                "record_id": record.get("id"),
                "version_id": version.get("version_id"),
                "record_type": record.get("record_type"),
                "title": record.get("title"),
                "source_state": "published",
            }
        )

        def walk(value: Any, prefix: str = ""):
            if isinstance(value, dict):
                for key, item in value.items():
                    walk(item, f"{prefix} {key}".strip())

            elif isinstance(value, list):
                for item in value:
                    walk(item, prefix)

            elif isinstance(value, (str, int, float)):
                text = str(value).strip()
                if text:
                    facts.append(f"{prefix}: {text}")

        walk(
            content,
            record.get("title") or record.get("record_type"),
        )

    cv_reference_included = bool(selected_cv_text)

    if selected_cv_text:
        facts.append(
            "Candidate-uploaded CV text (reference only): "
            + selected_cv_text[:30000]
        )

    unique = list(dict.fromkeys(facts))

    bounded = []
    total = 0
    max_total = 60000

    for fact in unique:
        remaining = max_total - total

        if remaining <= 0:
            break

        item = fact[:remaining]
        bounded.append(item)
        total += len(item)

    return {
        "facts": bounded,
        "sources": sources,
        "fact_count": len(bounded),
        "truncated": len(bounded) < len(unique),
        "cv_reference_included": cv_reference_included,
        "cv_reference_is_verified": False,
    }


def rank_candidate_cv_variants(
    assets: list[dict],
    opportunity: dict,
) -> list[dict]:
    """Rank existing candidate CV assets using metadata overlap only.

    This is a lightweight lexical heuristic, not semantic matching.
    Candidate selection remains mandatory.
    """
    opportunity = _as_dict(opportunity)

    def tokens(value: Any) -> set[str]:
        return {
            token
            for token in re.findall(
                r"[a-z0-9]+",
                str(value or "").lower(),
            )
            if len(token) > 2
        }

    role = tokens(
        " ".join(
            str(opportunity.get(key, ""))
            for key in (
                "title",
                "track",
                "description",
                "requirements",
            )
        )
    )

    ranked = []

    for raw_asset in assets or []:
        asset = _as_dict(raw_asset)

        if asset.get("category") != "cv":
            continue

        if asset.get("status") != "active":
            continue

        label = tokens(
            " ".join(
                str(asset.get(key, ""))
                for key in (
                    "title",
                    "cv_track",
                    "cv_variant_label",
                )
            )
        )

        overlap = sorted(role & label)
        score = min(100, len(overlap) * 12)

        rationale = (
            "Variant metadata matches opportunity signals: "
            + ", ".join(overlap)
            if overlap
            else (
                "No strong metadata match; candidate should "
                "review the original CV manually."
            )
        )

        ranked.append(
            {
                "asset_id": asset.get("asset_id"),
                "title": asset.get("title"),
                "cv_track": asset.get("cv_track"),
                "variant_key": asset.get("cv_variant_key"),
                "variant_label": asset.get("cv_variant_label"),
                "current_version_id": asset.get(
                    "current_version_id"
                ),
                "score": score,
                "rationale": rationale,
                "ranking_method": "metadata_token_overlap",
                "selection_required": True,
            }
        )

    ranked.sort(
        key=lambda row: (
            row["score"],
            row.get("title") or "",
        ),
        reverse=True,
    )

    return ranked


# ---------------------------------------------------------------------------
# Application reconfiguration
# ---------------------------------------------------------------------------

def _get_current_application_revision(repo, application_id: str):
    """Retrieve the revision referenced by the application head.

    CandidateDomainStore should expose get_current_application_revision().
    The fallback exists for older repository implementations, but the
    timestamp-based fallback is not authoritative.
    """
    getter = getattr(
        repo,
        "get_current_application_revision",
        None,
    )

    if callable(getter):
        return getter(application_id)

    # Compatibility fallback for older repository implementations.
    # This should be removed once all deployments expose the authoritative
    # head-pointer lookup.
    versions = repo.versions(
        "applications",
        application_id,
        1,
    ) or []

    if not versions:
        return None

    return versions[0]


def reconfigure_application_from_evidence(
    repo,
    application_id: str,
) -> dict | None:
    """Rebuild a saved application's plan after new process evidence arrives.

    A changed plan is written as a new immutable application revision.
    The expected revision ID protects against concurrent modifications.
    """
    app = repo.get("applications", application_id)

    if not app:
        return None

    current = _get_current_application_revision(
        repo,
        application_id,
    )

    if not current:
        return None

    revision_id = (
        current.get("version_id")
        or current.get("id")
    )

    if not revision_id:
        raise RuntimeError(
            "The current application revision has no revision identifier"
        )

    body = current.get("payload") or {}

    source = body.get("application_intelligence_input") or {}

    items = [
        row
        for row in repo.list("work_items", 100)
        if row.get("application_id") == application_id
    ]

    form_inspected = any(
        row.get("kind") == "application_form_inspection"
        and row.get("status") == "completed"
        for row in items
    )

    screening_discovered = any(
        row.get("kind") == "screening_question"
        for row in items
    )

    opportunity = body.get("opportunity") or {
        "title": body.get("title", ""),
        "employer": body.get("employer", ""),
    }

    plan = build_application_plan(
        opportunity=opportunity,
        instructions=source.get("instructions", ""),
        destinations=source.get("destinations", []),
        selected_destination_url=source.get(
            "selected_destination_url"
        ),
        form_inspected=form_inspected,
        screening_questions_discovered=screening_discovered,
    )

    old = body.get("application_plan") or {}

    unchanged = (
        old.get("studio_configuration")
        == plan.get("studio_configuration")
        and old.get("requirements") == plan.get("requirements")
        and old.get("destination_resolution")
        == plan.get("destination_resolution")
    )

    if unchanged:
        return {
            "changed": False,
            "revision_id": revision_id,
            "plan": old,
        }

    body.update(
        {
            "application_plan": plan,
            "application_destination": plan[
                "destination_resolution"
            ],
            "process_classification": plan[
                "process_classification"
            ],
        }
    )

    result = repo.append_application_revision_atomic(
        application_id,
        body,
        revision_id,
    )

    if not result:
        raise RuntimeError(
            "Application changed while its Studio was being reconfigured"
        )

    return {
        "changed": True,
        "revision_id": result.get("version_id"),
        "plan": plan,
        "approval_invalidated": True,
    }