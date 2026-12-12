
"""Standalone Firestore worker for Vardinal.

Runs:
- Candidate-initiated discovery requests from the Firestore queue.
- Scheduled global discovery.
- Account deletion maintenance.
- Gmail revocation maintenance.
- Pending asset upload reconciliation.

This worker never imports the legacy relational runtime.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import threading
import time

from datetime import datetime, timezone

from app.services.persistence.firestore_repositories import FirestoreClient
from app.services.persistence.firestore_discovery import discover_firestore
from app.services.persistence.firestore_discovery_queue import (
    process_next_discovery_request,
)
from app.workers.maintenance import (
    process_account_deletion_requests,
    process_gmail_revocation_requests,
    reconcile_asset_uploads,
)


log = logging.getLogger("vardinal.worker")

HEARTBEAT_COLLECTION = "system_workers"
HEARTBEAT_DOCUMENT = "oi-v16-maintenance"

HEARTBEAT_INTERVAL_SECONDS = 30
QUEUE_POLL_INTERVAL_SECONDS = 10
DEFAULT_DISCOVERY_INTERVAL_SECONDS = 1800
DEFAULT_MAINTENANCE_INTERVAL_SECONDS = 1800


def utc_now():
    return datetime.now(timezone.utc)


def process_manual_discovery_request(db):
    """Process at most one queued manual discovery request."""
    return asyncio.run(
        process_next_discovery_request(db)
    )


def run_once(
    db,
    *,
    run_scheduled_discovery=True,
    run_maintenance=True,
):
    """Run one worker cycle.

    Manual discovery requests are checked first.

    Scheduled discovery is skipped when a manual request
    actually invokes the discovery pipeline during this cycle.

    Maintenance runs independently when enabled.
    """

    heartbeat = (
        db.collection(HEARTBEAT_COLLECTION)
        .document(HEARTBEAT_DOCUMENT)
    )

    stop = threading.Event()

    def beat():
        while not stop.wait(HEARTBEAT_INTERVAL_SECONDS):
            stamp = utc_now()

            try:
                heartbeat.set(
                    {
                        "last_heartbeat_at": stamp,
                        "updated_at": stamp,
                    },
                    merge=True,
                )
            except Exception:
                log.exception(
                    "Unable to persist worker heartbeat"
                )

    stamp = utc_now()

    heartbeat.set(
        {
            "status": "running",
            "last_started_at": stamp,
            "last_heartbeat_at": stamp,
            "updated_at": stamp,
        },
        merge=True,
    )

    thread = threading.Thread(
        target=beat,
        name="vardinal-worker-heartbeat",
        daemon=True,
    )

    thread.start()

    try:
        # -----------------------------------------------------
        # 1. Process a candidate-initiated discovery request.
        # -----------------------------------------------------

        manual_discovery_result = (
            process_manual_discovery_request(db)
        )

        # The queue processor returns {"processed": False}
        # when there is no eligible request. A dictionary
        # existing by itself does not mean work was performed.
        manual_request_processed = (
            isinstance(manual_discovery_result, dict)
            and manual_discovery_result.get("processed") is True
        )

        if manual_request_processed:
            log.info(
                "Manual discovery request processed: %s",
                manual_discovery_result,
            )

        # -----------------------------------------------------
        # 2. Run scheduled global discovery when due.
        #
        # Avoid a second global discovery invocation when a
        # manual request has already invoked the pipeline.
        # -----------------------------------------------------

        discovery_result = None

        if (
            run_scheduled_discovery
            and not manual_request_processed
        ):
            log.info(
                "Starting scheduled Firestore discovery"
            )

            discovery_result = asyncio.run(
                discover_firestore(
                    db,
                    force=False,
                )
            )

        # -----------------------------------------------------
        # 3. Run maintenance jobs when due.
        # -----------------------------------------------------

        deletion_results = None
        revocation_results = None
        pending_uploads = None

        if run_maintenance:
            log.info(
                "Starting Firestore maintenance jobs"
            )

            deletion_results = (
                process_account_deletion_requests(db)
            )

            revocation_results = (
                process_gmail_revocation_requests(db)
            )

            pending_uploads = (
                reconcile_asset_uploads(db)
            )

        # -----------------------------------------------------
        # 4. Persist worker health.
        # -----------------------------------------------------

        stamp = utc_now()

        heartbeat.set(
            {
                "status": "healthy",
                "last_completed_at": stamp,
                "last_heartbeat_at": stamp,
                "last_error": None,
                "updated_at": stamp,
            },
            merge=True,
        )

        return {
            "manual_discovery": manual_discovery_result,
            "scheduled_discovery": discovery_result,
            "account_deletions": deletion_results,
            "gmail_revocations": revocation_results,
            "pending_asset_uploads": pending_uploads,
        }

    except Exception as exc:
        stamp = utc_now()

        try:
            heartbeat.set(
                {
                    "status": "degraded",
                    "last_heartbeat_at": stamp,
                    "last_error": str(exc)[:1000],
                    "updated_at": stamp,
                },
                merge=True,
            )
        except Exception:
            log.exception(
                "Unable to persist worker failure status"
            )

        raise

    finally:
        stop.set()
        thread.join(timeout=2)


def main():
    parser = argparse.ArgumentParser(
        description="Vardinal Firestore worker"
    )

    parser.add_argument(
        "--once",
        action="store_true",
        help=(
            "Process one queue request, scheduled discovery "
            "cycle and maintenance cycle, then exit"
        ),
    )

    parser.add_argument(
        "--interval",
        type=int,
        default=DEFAULT_DISCOVERY_INTERVAL_SECONDS,
        help="Seconds between scheduled global discovery cycles",
    )

    parser.add_argument(
        "--poll-interval",
        type=int,
        default=QUEUE_POLL_INTERVAL_SECONDS,
        help="Seconds between manual discovery queue checks",
    )

    parser.add_argument(
        "--maintenance-interval",
        type=int,
        default=DEFAULT_MAINTENANCE_INTERVAL_SECONDS,
        help="Seconds between maintenance cycles",
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format=(
            "%(asctime)s %(levelname)s "
            "%(name)s %(message)s"
        ),
    )

    db = FirestoreClient().client

    if args.once:
        result = run_once(
            db,
            run_scheduled_discovery=True,
            run_maintenance=True,
        )

        print(result)
        return

    discovery_interval = max(60, args.interval)
    poll_interval = max(5, args.poll_interval)
    maintenance_interval = max(
        60,
        args.maintenance_interval,
    )

    # Run scheduled discovery and maintenance immediately
    # on worker startup.
    last_discovery_at = 0.0
    last_maintenance_at = 0.0

    log.info(
        "Vardinal worker started. "
        "Queue polling: %ss, scheduled discovery: %ss, "
        "maintenance: %ss",
        poll_interval,
        discovery_interval,
        maintenance_interval,
    )

    while True:
        cycle_started_at = time.monotonic()

        discovery_due = (
            cycle_started_at - last_discovery_at
            >= discovery_interval
        )

        maintenance_due = (
            cycle_started_at - last_maintenance_at
            >= maintenance_interval
        )

        try:
            result = run_once(
                db,
                run_scheduled_discovery=discovery_due,
                run_maintenance=maintenance_due,
            )

            manual_result = result.get(
                "manual_discovery"
            )

            if (
                manual_result is not None
                and manual_result.get("processed") is True
                and discovery_due
            ):
                # The manual request already invoked global
                # discovery, so reset the scheduled timer.
                last_discovery_at = time.monotonic()

            elif discovery_due:
                last_discovery_at = time.monotonic()

            if maintenance_due:
                last_maintenance_at = time.monotonic()

            if (
                isinstance(manual_result, dict)
                and manual_result.get("processed") is True
            ):
                log.info(
                    "Manual discovery cycle completed: %s",
                    manual_result,
                )

            if result.get("scheduled_discovery") is not None:
                log.info(
                    "Scheduled discovery cycle completed: %s",
                    result["scheduled_discovery"],
                )

        except Exception:
            log.exception(
                "Worker cycle failed"
            )

            # Avoid repeatedly executing a failing scheduled
            # operation on every queue polling cycle.
            if discovery_due:
                last_discovery_at = time.monotonic()

            if maintenance_due:
                last_maintenance_at = time.monotonic()

        elapsed = time.monotonic() - cycle_started_at

        sleep_seconds = max(
            1,
            poll_interval - elapsed,
        )

        time.sleep(sleep_seconds)


if __name__ == "__main__":
    main()
