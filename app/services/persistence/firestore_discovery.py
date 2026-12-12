
"""Firestore-native discovery orchestration.

Reuses vetted source collectors and persists discovery state through
Firestore repositories. This module does not use ORM persistence.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import uuid

from collections import Counter
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace

from google.cloud import firestore

from app.core.config import settings
from app.discovery.sources import (
    remoteok,
    arbeitnow,
    jobicy,
    weworkremotely,
    adzuna,
    greenhouse,
    ashby,
    lever,
    smartrecruiters,
    recruitee,
    workable,
    personio,
    workday,
    bamboohr,
    breezy,
    teamtailor,
    rippling,
    usajobs,
    remotive,
    himalayas,
    myjobmag,
    brave_web_discovery,
    brave_llm_context_discovery,
    brave_news_discovery,
    career_page,
    _PENDING_URLS,
    _PENDING_DEDUP,
)
from app.discovery.source_operations import record_source_health
from app.services.classification.application_channels import (
    classify_application_channel,
)
from app.services.classification.scoring import (
    classify_opportunity_type,
)
from app.services.intelligence.globalization import normalize_country
from app.services.persistence.firestore_shared import SharedOpportunityStore


log = logging.getLogger("vardinal.discovery.firestore")


class FirestoreDiscoveryAdapter:
    """Narrow adapter consumed by source collectors.

    It exposes no ORM or SQLAlchemy session interface.
    """

    def __init__(self, db):
        self.db = db
        self.store = SharedOpportunityStore(db)

    def ingest(
        self,
        source,
        sid,
        company,
        title,
        location,
        description,
        url,
        published="",
    ):
        from urllib.parse import (
            parse_qsl,
            urlparse,
            urlunparse,
            urlencode,
        )
        import re

        from hashlib import sha256

        if not title or not url:
            return 0

        parsed = urlparse(str(url))

        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return 0

        normal = lambda value: re.sub(
            r"[^a-z0-9]+",
            " ",
            str(value or "").casefold(),
        ).strip()

        # Cross-source identity: employer + role + evidenced country.
        # City-level differences do not fragment the same country-wide
        # posting. Remote and unknown geography remain explicit.
        country_key = ""

        try:
            parts = [
                part.strip()
                for part in str(location or "").split(",")
                if part.strip()
            ]

            for part in reversed(parts):
                try:
                    country_key = normalize_country(part)[1]
                    break
                except ValueError:
                    continue

        except Exception:
            pass

        location_key = country_key or normal(
            location or "Not specified"
        )

        employer_identity = normal(company or "Unknown")

        if employer_identity in {
            "unknown",
            "not specified",
            "n a",
            "none",
        }:
            employer_identity = normal(
                parsed.hostname or "unknown employer"
            )

        clean_url = urlunparse(
            (
                parsed.scheme.lower(),
                parsed.netloc.lower(),
                parsed.path.rstrip("/"),
                "",
                urlencode(
                    sorted(
                        (key, value)
                        for key, value in parse_qsl(parsed.query)
                        if not key.lower().startswith("utm_")
                        and key.lower()
                        not in {"ref", "source", "fbclid", "gclid"}
                    )
                ),
                "",
            )
        )

        # Prefer stable requisition identifiers. Otherwise, use the
        # canonical URL so distinct roles are not accidentally collapsed.
        requisition_id = str(sid or "").strip()

        identity = (
            ("source_id", str(source).casefold(), requisition_id)
            if requisition_id and requisition_id != str(url)
            else ("canonical_url", clean_url)
        )

        dedup = sha256(
            "|".join(
                map(
                    str,
                    (
                        employer_identity,
                        normal(title),
                        location_key,
                        *identity,
                    ),
                )
            ).encode()
        ).hexdigest()

        channel = classify_application_channel(
            str(description or ""),
            str(url),
        )

        # Extract country only when a location component is an exact
        # recognized country name or code.
        # This is descriptive geography, not candidate eligibility proof.
        country_name = ""
        country_code = ""

        try:
            parts = [
                part.strip()
                for part in str(location or "").split(",")
                if part.strip()
            ]

            for part in reversed(parts):
                try:
                    country_name, country_code = normalize_country(part)
                    break
                except ValueError:
                    continue

        except Exception:
            pass

        geography = {
            "location_text": str(location or ""),
            "country": country_name,
            "country_code": country_code,
            "country_codes": [country_code] if country_code else [],
            "eligible_country_codes": [],
            "eligibility_status": "unknown",
        }

        payload = {
            "source": str(source)[:80],
            "source_id": str(sid or url)[:300],
            "company": str(company or "Unknown")[:300],
            "title": str(title)[:500],
            "location": str(location or "Not specified")[:500],
            "description": str(description or "")[:40000],
            "url": str(url).split("#")[0][:2000],
            "published_at": str(published or "")[:100],
            "score": None,
            "track": None,
            "eligibility": "unassessed",
            "reasons": [],
            "eligibility_evidence": [],
            "qualification": "unassessed",
            "opportunity_type": classify_opportunity_type(
                str(title),
                str(description or ""),
                str(location or ""),
            ),
            "application_method": channel["method"],
            "application_method_confidence": channel["confidence"],
            "application_email": channel["recipient"],
            "application_method_evidence": channel["evidence"],
            "dedup_hash": dedup,
            "canonical_url": clean_url,
            "verification_status": "new",
            "active": True,
            "last_seen_at": datetime.now(timezone.utc),
            "primary_source": str(source)[:100],
            "geography": geography,
        }

        existed = self.store.get_opportunity(dedup) is not None

        self.store.upsert_opportunity(
            canonical_key=dedup,
            payload=payload,
            source={
                "source": str(source)[:80],
                "source_id": str(sid or url)[:300],
                "url": clean_url,
            },
        )

        return 0 if existed else 1

    def enabled_watches(self):
        watches = []

        for user in self.db.collection("users").stream():
            company_watches = (
                user.reference
                .collection("company_watches")
                .where("enabled", "==", True)
                .stream()
            )

            for snapshot in company_watches:
                data = snapshot.to_dict() or {}

                # Company watches are candidate-requested sources.
                # Each is scheduled at a bounded 24-hour cadence.
                # Failures receive a 12-hour backoff.
                now = datetime.now(timezone.utc)

                due_at = data.get("next_scan_at")

                if due_at and due_at.tzinfo is None:
                    due_at = due_at.replace(tzinfo=timezone.utc)

                if due_at and due_at > now:
                    continue

                last = data.get("last_scanned_at")

                if last and last.tzinfo is None:
                    last = last.replace(tzinfo=timezone.utc)

                if last and now - last < timedelta(hours=24):
                    continue

                watches.append(
                    SimpleNamespace(
                        id=snapshot.id,
                        owner_uid=user.id,
                        name=data.get("name", snapshot.id),
                        career_url=data.get("career_url", ""),
                        last_scanned_at=last,
                        last_error=data.get("last_error", ""),
                    )
                )

        return watches

    def save_watch_state(self, watch):
        failed = bool(watch.last_error)

        next_scan = datetime.now(timezone.utc) + (
            timedelta(hours=12)
            if failed
            else timedelta(hours=24)
        )

        (
            self.db.collection("users")
            .document(watch.owner_uid)
            .collection("company_watches")
            .document(str(watch.id))
            .set(
                {
                    "last_scanned_at": watch.last_scanned_at,
                    "last_error": watch.last_error,
                    "next_scan_at": next_scan,
                },
                merge=True,
            )
        )


class CandidateCompanyDiscoveryAdapter:
    """Candidate-private vacancy ingestion for manually scanned companies.

    Keeps company vacancies separate from the global opportunity index.

    The parent company document must belong to the authenticated candidate:
        candidate_source_submissions/{company_id}

    Roles are stored beneath that document:
        candidate_source_submissions/{company_id}/roles/{role_id}

    The adapter intentionally implements the same ingest() interface used
    by the existing source collectors.
    """

    def __init__(
        self,
        db,
        *,
        owner_uid: str,
        company_id: str,
        company_name: str,
    ):
        self.db = db
        self.owner_uid = str(owner_uid)
        self.company_id = str(company_id)
        self.company_name = str(company_name or "Unknown employer")

        if not self.owner_uid or not self.company_id:
            raise ValueError(
                "Candidate UID and company ID are required."
            )

        self.company_ref = (
            db.collection("candidate_source_submissions")
            .document(self.company_id)
        )

        snapshot = self.company_ref.get()

        if not snapshot.exists:
            raise ValueError(
                "Candidate company record does not exist."
            )

        company_data = snapshot.to_dict() or {}

        owners = {
            str(value)
            for value in (
                company_data.get("owner_uid"),
                company_data.get("discovered_by_uid"),
            )
            if value
        }

        if not owners or owners != {self.owner_uid}:
            raise PermissionError(
                "Candidate does not own this company record."
            )

        self.roles_ref = self.company_ref.collection("roles")

        self._seen_role_ids = set()

        self.stats = {
            "discovered": 0,
            "new": 0,
            "updated": 0,
            "rejected": 0,
        }

    @staticmethod
    def _canonical_url(url):
        """Normalize a vacancy URL and remove common tracking parameters."""
        from urllib.parse import (
            parse_qsl,
            urlparse,
            urlunparse,
            urlencode,
        )

        if not url:
            return ""

        parsed = urlparse(str(url).strip())

        if (
            parsed.scheme.lower() != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            return ""

        try:
            port = parsed.port
        except ValueError:
            return ""

        if port not in (None, 443):
            return ""

        hostname = parsed.hostname.lower().rstrip(".")

        if (
            hostname in {"localhost", "localhost.localdomain"}
            or hostname.endswith((".local", ".internal"))
        ):
            return ""

        query = urlencode(
            sorted(
                (key, value)
                for key, value in parse_qsl(parsed.query)
                if not key.lower().startswith("utm_")
                and key.lower() not in {
                    "ref",
                    "source",
                    "fbclid",
                    "gclid",
                }
            )
        )

        return urlunparse(
            (
                "https",
                hostname,
                parsed.path.rstrip("/") or "/",
                "",
                query,
                "",
            )
        )

    def ingest(
        self,
        source,
        sid,
        company,
        title,
        location,
        description,
        url,
        published="",
    ):
        """Create or update a candidate-private vacancy.

        Returns:
            1: newly created vacancy
            0: existing vacancy updated or duplicate within this scan
        """

        from hashlib import sha256

        if not title or not url:
            self.stats["rejected"] += 1
            return 0

        clean_url = self._canonical_url(url)

        if not clean_url:
            self.stats["rejected"] += 1
            return 0

        # The canonical URL is the stable identity for a role.
        # This deduplicates repeated observations across ATS collectors
        # and subsequent scans of the same company.
        role_id = sha256(
            clean_url.casefold().encode("utf-8")
        ).hexdigest()[:40]

        if role_id in self._seen_role_ids:
            return 0

        self._seen_role_ids.add(role_id)
        self.stats["discovered"] += 1

        role_ref = self.roles_ref.document(role_id)
        existing_snapshot = role_ref.get()
        existing = (
            existing_snapshot.to_dict() or {}
            if existing_snapshot.exists
            else {}
        )

        now = datetime.now(timezone.utc)

        employer_name = str(
            company or self.company_name
        )[:300]

        role_title = str(title).strip()[:500]

        role_location = str(
            location or "Not specified"
        )[:500]

        role_description = str(
            description or ""
        )[:40000]

        source_name = str(source or "Unknown source")[:100]
        source_id = str(sid or url)[:300]

        channel = classify_application_channel(
            role_description,
            clean_url,
        )

        # Geographic normalization is descriptive only.
        country_name = ""
        country_code = ""

        location_parts = [
            part.strip()
            for part in role_location.split(",")
            if part.strip()
        ]

        for part in reversed(location_parts):
            try:
                country_name, country_code = normalize_country(part)
                break
            except ValueError:
                continue

        geography = {
            "location_text": role_location,
            "country": country_name,
            "country_code": country_code,
            "country_codes": (
                [country_code] if country_code else []
            ),
            "eligible_country_codes": [],
            "eligibility_status": "unknown",
        }

        # Keep source provenance when the same role is observed
        # through multiple feeds or during repeated scans.
        source_names = set(
            str(item)
            for item in existing.get("source_names", []) or []
        )
        source_names.add(source_name)

        source_references = list(
            existing.get("source_references", []) or []
        )

        reference = {
            "source": source_name,
            "source_id": source_id,
            "url": clean_url,
            "last_seen_at": now,
        }

        reference_exists = any(
            item.get("source") == source_name
            and item.get("url") == clean_url
            for item in source_references
            if isinstance(item, dict)
        )

        if not reference_exists:
            source_references.append(reference)

        # Bound the provenance array.
        source_references = source_references[-20:]

        payload = {
            "id": role_id,
            "role_id": role_id,
            "company_id": self.company_id,
            "owner_uid": self.owner_uid,
            "company": employer_name,
            "title": role_title,
            "source": source_name,
            "source_id": source_id,
            "source_names": sorted(source_names),
            "source_references": source_references,
            "location": role_location,
            "description": (
                role_description
                or existing.get("description", "")
            ),
            "url": clean_url,
            "canonical_url": clean_url,
            "published_at": (
                str(published)[:100]
                if published
                else existing.get("published_at", "")
            ),
            "application_method": channel["method"],
            "application_method_confidence": channel["confidence"],
            "application_email": channel["recipient"],
            "application_method_evidence": channel["evidence"],
            "opportunity_type": classify_opportunity_type(
                role_title,
                role_description,
                role_location,
            ),
            "geography": geography,
            "eligibility": "unassessed",
            "qualification": "unassessed",
            "score": None,
            "track": None,
            "reasons": [],
            "eligibility_evidence": [],
            "verification_status": "source_observed_unverified",
            "status": "open_unverified",
            "active": True,
            "first_seen_at": (
                existing.get("first_seen_at")
                or existing.get("created_at")
                or now
            ),
            "discovered_at": (
                existing.get("discovered_at") or now
            ),
            "last_seen_at": now,
            "updated_at": now,
        }

        # Merge preserves fields that may have been added by later
        # candidate-specific workflows, while refreshing source evidence.
        role_ref.set(payload, merge=True)

        if existing_snapshot.exists:
            self.stats["updated"] += 1
            return 0

        self.stats["new"] += 1
        return 1

    def count_active_roles(self):
        """Count active roles belonging to this candidate's company."""
        count = 0

        for snapshot in self.roles_ref.stream():
            data = snapshot.to_dict() or {}

            if data.get("active", True):
                count += 1

        return count


async def discover_firestore(db, force=False):
    """Run shared public-source discovery with a Firestore lease."""

    store = SharedOpportunityStore(db)
    adapter = FirestoreDiscoveryAdapter(db)

    lease = (
        db.collection("system_locks")
        .document("discovery")
    )

    now = datetime.now(timezone.utc)
    lease_token = uuid.uuid4().hex
    lease_duration = timedelta(minutes=5)

    # Firestore transaction prevents two worker instances from
    # executing discovery concurrently.
    transaction = db.transaction()

    @firestore.transactional
    def acquire(tx):
        snapshot = lease.get(transaction=tx)
        data = snapshot.to_dict() or {}

        until = data.get("lease_until")

        if until and until > now:
            return False

        tx.set(
            lease,
            {
                "owner": "vardinal-discovery",
                "lease_token": lease_token,
                "lease_until": now + lease_duration,
                "updated_at": now,
            },
        )

        return True

    if not acquire(transaction):
        return {
            "skipped": (
                "another discovery scan owns the Firestore lease"
            )
        }

    lease_lost = asyncio.Event()

    async def heartbeat():
        while True:
            await asyncio.sleep(60)

            stamp = datetime.now(timezone.utc)
            heartbeat_transaction = db.transaction()

            @firestore.transactional
            def renew(tx):
                snapshot = lease.get(transaction=tx)
                current = snapshot.to_dict() or {}

                if current.get("lease_token") != lease_token:
                    return False

                tx.set(
                    lease,
                    {
                        "owner": "vardinal-discovery",
                        "lease_token": lease_token,
                        "lease_until": stamp + lease_duration,
                        "updated_at": stamp,
                    },
                    merge=True,
                )

                return True

            if not renew(heartbeat_transaction):
                log.error(
                    "Discovery lease ownership lost; "
                    "scan result will be discarded"
                )
                lease_lost.set()
                return

    heartbeat_task = asyncio.create_task(heartbeat())
    run_id = None

    names = [
        "Remote OK",
        "Arbeitnow",
        "Jobicy",
        "We Work Remotely",
        "Adzuna",
        "Greenhouse",
        "Ashby",
        "Lever",
        "Remotive",
        "Himalayas",
        "MyJobMag",
        "Brave web search",
        "Brave LLM context",
        "Brave news search",
        "SmartRecruiters",
        "Recruitee",
        "Workable",
        "Personio",
        "Workday",
        "BambooHR",
        "Breezy HR",
        "Teamtailor",
        "Rippling",
        "USAJOBS",
    ]

    stats = {}
    new_count = 0

    def last_attempt(source):
        for prior in history:
            try:
                results = json.loads(
                    prior.get("source_results") or "{}"
                )
            except Exception:
                results = {}

            if source in results and prior.get("finished_at"):
                stamp = prior["finished_at"]

                return (
                    stamp.replace(tzinfo=timezone.utc)
                    if stamp.tzinfo is None
                    else stamp
                )

        return None

    def due(source, hours):
        stamp = last_attempt(source)

        return (
            force
            or stamp is None
            or now - stamp >= timedelta(hours=hours)
        )

    try:
        run_id = store.start_discovery(names)
        history = store.recent_discovery_runs(100)

        _PENDING_URLS.clear()
        _PENDING_DEDUP.clear()

        tasks = [
            ("Remote OK", remoteok(adapter)),
            (
                "Arbeitnow",
                arbeitnow(adapter)
                if settings.arbeitnow_enabled
                else asyncio.sleep(0, result=0),
            ),
            (
                "Jobicy",
                jobicy(adapter)
                if settings.jobicy_enabled
                else asyncio.sleep(0, result=0),
            ),
            (
                "We Work Remotely",
                weworkremotely(adapter)
                if settings.weworkremotely_enabled
                else asyncio.sleep(0, result=0),
            ),
            ("Adzuna", adzuna(adapter)),
            (
                "Greenhouse",
                greenhouse(
                    adapter,
                    settings.csv(settings.greenhouse_board_tokens),
                ),
            ),
            (
                "Ashby",
                ashby(
                    adapter,
                    settings.csv(settings.ashby_board_names),
                ),
            ),
            (
                "Lever",
                lever(adapter, settings.csv(settings.lever_sites)),
            ),
            (
                "SmartRecruiters",
                smartrecruiters(
                    adapter,
                    settings.csv(settings.smartrecruiters_companies),
                ),
            ),
            (
                "Recruitee",
                recruitee(
                    adapter,
                    settings.csv(settings.recruitee_companies),
                ),
            ),
            (
                "Workable",
                workable(
                    adapter,
                    settings.csv(settings.workable_accounts),
                ),
            ),
            (
                "Personio",
                personio(
                    adapter,
                    settings.csv(settings.personio_accounts),
                ),
            ),
            (
                "Workday",
                workday(
                    adapter,
                    settings.csv(settings.workday_boards),
                ),
            ),
            (
                "BambooHR",
                bamboohr(
                    adapter,
                    settings.csv(settings.bamboohr_companies),
                ),
            ),
            (
                "Breezy HR",
                breezy(
                    adapter,
                    settings.csv(settings.breezy_boards),
                ),
            ),
            (
                "Teamtailor",
                teamtailor(
                    adapter,
                    settings.csv(settings.teamtailor_feeds),
                ),
            ),
            (
                "Rippling",
                rippling(
                    adapter,
                    settings.csv(settings.rippling_boards),
                ),
            ),
            (
                "USAJOBS",
                usajobs(
                    adapter,
                    settings.usajobs_api_key,
                    settings.usajobs_user_agent,
                ),
            ),
        ]

        brave_hours = max(
            1,
            min(168, int(settings.brave_scan_interval_hours or 24)),
        )

        for name, function, hours, enabled in [
            (
                "Brave web search",
                brave_web_discovery,
                brave_hours,
                bool(settings.brave_search_api_key),
            ),
            (
                "Brave LLM context",
                brave_llm_context_discovery,
                brave_hours,
                bool(settings.brave_search_api_key),
            ),
            (
                "Brave news search",
                brave_news_discovery,
                brave_hours,
                bool(settings.brave_search_api_key),
            ),
        ]:
            if enabled and due(name, hours):
                tasks.append((name, function(adapter)))
            elif enabled:
                stats[name] = f"skipped: {hours}-hour cooldown"
            else:
                stats[name] = "skipped: API key not configured"

        if due("Remotive", 6):
            tasks.append(("Remotive", remotive(adapter)))
        else:
            stats["Remotive"] = (
                "skipped: six-hour rate-limit cooldown"
            )

        if settings.himalayas_enabled and due("Himalayas", 24):
            tasks.append(("Himalayas", himalayas(adapter)))
        elif settings.himalayas_enabled:
            stats["Himalayas"] = (
                "skipped: 24-hour refresh cooldown"
            )

        if due("MyJobMag", 24):
            tasks.append(("MyJobMag", myjobmag(adapter)))
        else:
            stats["MyJobMag"] = "skipped: 24-hour cooldown"

        async def timed(name, coroutine):
            started = time.monotonic()

            try:
                value = await coroutine

                if isinstance(value, str) and value.startswith("skipped:"):
                    outcome = value
                else:
                    outcome = {
                        "status": (
                            "healthy_with_results"
                            if int(value or 0) > 0
                            else "healthy_zero_results"
                        ),
                        "new_records": int(value or 0),
                        "completed_units": None,
                        "failed_units": 0,
                        "observation_complete": True,
                        "error": "",
                    }

            except Exception as exc:
                outcome = {
                    "status": (
                        "partial_failure"
                        if int(getattr(exc, "completed_units", 0) or 0) > 0
                        else "failed"
                    ),
                    "new_records": int(
                        getattr(exc, "new_records", 0) or 0
                    ),
                    "completed_units": int(
                        getattr(exc, "completed_units", 0) or 0
                    ),
                    "failed_units": int(
                        getattr(exc, "failed_units", 1) or 1
                    ),
                    "observation_complete": False,
                    "error": str(exc)[:500],
                }

            return outcome, round(
                (time.monotonic() - started) * 1000
            )

        timed_results = await asyncio.gather(
            *(timed(name, task) for name, task in tasks)
        )

        if lease_lost.is_set():
            raise RuntimeError(
                "Discovery lease ownership was lost during scan"
            )

        source_latencies = {}

        for (name, _), (result, latency_ms) in zip(
            tasks,
            timed_results,
        ):
            source_latencies[name] = latency_ms
            stats[name] = result

        for watch in adapter.enabled_watches():
            try:
                stats["Company: " + watch.name] = await career_page(
                    adapter,
                    watch,
                )
            except Exception as exc:
                stats["Company: " + watch.name] = (
                    "error: " + str(exc)[:160]
                )

            adapter.save_watch_state(watch)

        new_count = sum(
            int(value.get("new_records", 0))
            if isinstance(value, dict)
            else 0
            for value in stats.values()
        )

        sample_rows = store.list_opportunities(
            limit=200,
            active_only=True,
        )

        indexed = len(sample_rows)

        # Persist durable per-source health, not just a transient
        # discovery run summary.
        source_country_counts = {}

        for row in sample_rows:
            geography = row.get("geography") or {}
            code = geography.get("country_code")

            if not code:
                continue

            for source_name in (
                row.get("source_names", [])
                or [row.get("primary_source", "Unknown")]
            ):
                source_country_counts.setdefault(
                    str(source_name),
                    Counter(),
                )[code] += 1

        configured_sources = {
            "Greenhouse": bool(
                settings.csv(settings.greenhouse_board_tokens)
            ),
            "Ashby": bool(
                settings.csv(settings.ashby_board_names)
            ),
            "Lever": bool(settings.csv(settings.lever_sites)),
            "SmartRecruiters": bool(
                settings.csv(settings.smartrecruiters_companies)
            ),
            "Recruitee": bool(
                settings.csv(settings.recruitee_companies)
            ),
            "Workable": bool(
                settings.csv(settings.workable_accounts)
            ),
            "Personio": bool(
                settings.csv(settings.personio_accounts)
            ),
            "Workday": bool(
                settings.csv(settings.workday_boards)
            ),
            "BambooHR": bool(
                settings.csv(settings.bamboohr_companies)
            ),
            "Breezy HR": bool(
                settings.csv(settings.breezy_boards)
            ),
            "Teamtailor": bool(
                settings.csv(settings.teamtailor_feeds)
            ),
            "Rippling": bool(
                settings.csv(settings.rippling_boards)
            ),
            "USAJOBS": bool(
                settings.usajobs_api_key
                and settings.usajobs_user_agent
            ),
            "Remote OK": True,
            "Arbeitnow": bool(settings.arbeitnow_enabled),
            "Jobicy": bool(settings.jobicy_enabled),
            "We Work Remotely": bool(
                settings.weworkremotely_enabled
            ),
            "Remotive": True,
            "Himalayas": bool(settings.himalayas_enabled),
            "MyJobMag": True,
            "Adzuna": bool(
                settings.adzuna_app_id
                and settings.adzuna_app_key
                and settings.csv(settings.adzuna_countries)
            ),
            "Brave web search": bool(settings.brave_search_api_key),
            "Brave LLM context": bool(settings.brave_search_api_key),
            "Brave news search": bool(settings.brave_search_api_key),
        }

        for source_name, result in stats.items():
            try:
                health = record_source_health(
                    db,
                    source_name,
                    result,
                    vacancy_count=sum(
                        1
                        for row in sample_rows
                        if source_name
                        in (
                            row.get("source_names", [])
                            or [row.get("primary_source", "Unknown")]
                        )
                    ),
                    country_counts=source_country_counts.get(
                        source_name,
                        {},
                    ),
                    configured=configured_sources.get(
                        source_name,
                        True,
                    ),
                )

                health["last_latency_ms"] = source_latencies.get(
                    source_name
                )

                health_document_id = hashlib.sha256(
                    source_name.encode()
                ).hexdigest()[:32]

                (
                    db.collection("source_health")
                    .document(health_document_id)
                    .set(
                        {
                            "last_latency_ms": source_latencies.get(
                                source_name
                            )
                        },
                        merge=True,
                    )
                )

            except Exception:
                log.exception(
                    "Could not persist source health for %s",
                    source_name,
                )

        failures = [
            f"{key}: {value.get('error', 'provider failure')}"
            for key, value in stats.items()
            if isinstance(value, dict)
            and value.get("status")
            in {
                "failed",
                "partial_failure",
                "rate_limited",
                "provider_unavailable",
            }
        ]

        failures.extend(
            f"{key}: {value[7:]}"
            for key, value in stats.items()
            if isinstance(value, str)
            and value.startswith("error:")
        )

        store.finish_discovery(
            run_id,
            indexed_count=new_count,
            error_count=len(failures),
            errors=failures,
        )

        (
            db.collection("discovery_runs")
            .document(run_id)
            .set(
                {
                    "source_results": stats,
                    "total_new": new_count,
                    "total_indexed_sample": indexed,
                    "source_latencies_ms": source_latencies,
                },
                merge=True,
            )
        )

        return {
            "sources": stats,
            "new": new_count,
            "total_indexed_sample": indexed,
            "run_id": run_id,
        }

    except Exception as exc:
        if run_id:
            store.fail_discovery(run_id, exc)

        raise

    finally:
        heartbeat_task.cancel()

        try:
            await heartbeat_task
        except asyncio.CancelledError:
            pass

        # Release only the lease still owned by this worker.
        # A release failure should not mask the discovery result/error.
        try:
            stamp = datetime.now(timezone.utc)
            release_transaction = db.transaction()

            @firestore.transactional
            def release(tx):
                snapshot = lease.get(transaction=tx)
                current = snapshot.to_dict() or {}

                if current.get("lease_token") == lease_token:
                    tx.set(
                        lease,
                        {
                            "lease_until": stamp,
                            "lease_token": None,
                            "updated_at": stamp,
                        },
                        merge=True,
                    )

            release(release_transaction)

        except Exception:
            log.exception("Could not release discovery lease")
