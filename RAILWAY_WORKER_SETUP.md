# Railway worker service setup

Create a second Railway service from the same repository and use `Dockerfile.v16.worker` as its Dockerfile. Attach the same Firebase service account/workload identity and required discovery source environment variables as the web service. Do not run the legacy `app.worker` or `app.main` entrypoints.

The worker command is `python -m app.v16_worker --interval 1800`. It runs discovery on the configured source cooldowns, processes account-deletion requests with retry/backoff, reconciles pending asset upload manifests, and writes `system_workers/oi-v16-maintenance` heartbeat data. Configure alerts for `status=degraded`, stale `last_completed_at`, and any account deletion request in `dead_letter`.

The web service `/health/ready` will remain degraded until a fresh successful worker heartbeat is present. This is intentional: the product depends on scheduled discovery and supervised account lifecycle processing.
