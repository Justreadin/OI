# Vardinal

Candidate-side opportunity intelligence and application operating system.

This release candidate is **22.8.0-opportunity-sharing-and-application-continuity**. See `VARDINAL_V22_8_0_OPPORTUNITY_SHARING_RELEASE_NOTES.md` and `VARDINAL_V22_8_0_VALIDATION.md` for implementation and validation details.

## Product routes
- Public landing: `/`
- Authentication: `/auth`
- Authenticated workspace: `/workspace`
- Primary destinations: `/briefing`, `/opportunities`, `/applications`, `/profile`, `/career`, `/settings`
- Public shared opportunity: `/s/{token}` (no account required to view)
- Apply continuation: `/apply/continue#<share-token>` (token remains in the browser fragment until stored in session storage)
- Application Studio: `/applications/{application_id}/studio`
- Submission Proof: `/applications/{application_id}/proof`

## Global onboarding and discovery
- First-run onboarding: `/onboarding` (optional regional context; skippable; workspace is created before this step).
- Candidate-declared region preferences: `GET/PATCH /api/v16/region-preferences`.
- Bounded public company-site scan: `POST /api/v16/discovery/opportunities/scan-company`; candidate-triggered, UID-scoped, robots-aware and same-site only.
- Regional pricing and billing are not enabled.

## Runtime
- API: `app.v16_app:app` (FastAPI)
- Worker: `python -m app.v16_worker`
- Firestore: primary application and intelligence metadata store
- Cloudinary: binary evidence storage

## Local validation

```bash
PYTHONPATH=. pytest -q
python -m compileall -q app tests scripts
```

## Provider and production acceptance

Preflight configured integrations:

```bash
PYTHONPATH=. python scripts/vardinal_acceptance.py
```

Contact configured public ATS providers using the supplied board identifiers:

```bash
PYTHONPATH=. python scripts/vardinal_acceptance.py --live-providers
```

Run disposable Firestore and Cloudinary production probes only after confirming the target project and approving writes:

```bash
VARDINAL_ACCEPTANCE_ALLOW_WRITES=1 PYTHONPATH=. python scripts/vardinal_acceptance.py --live-production
```

Detailed source-health telemetry is operator-only. Configure Firebase custom claims (`admin`, `operator`, or `roles` containing either role) or `VARDINAL_OPERATOR_UIDS` with trusted operator UIDs. The curated source directory remains available to candidate accounts.

This release is a validated local engineering candidate, not production-certified. Live provider credentials, production service acceptance, browser visual acceptance, OAuth, browser isolation and deployment/rollback remain explicit gates.


## Candidate-side product boundary

Vardinal is a candidate-side Opportunity Intelligence platform. All discovery, company-site inspection, company watchlists, profile, evidence, application, career and regional-context capabilities exist to help an individual discover, evaluate, pursue and learn from professional opportunities. Company records and public careers-page scans are internal discovery infrastructure; they are not employer products, employer accounts, recruitment dashboards or employer-facing services. Candidate-triggered company-site scan results are stored beneath the authenticated candidate UID.

## Frictionless workspace creation

After successful authentication and the required email-verification step for email/password accounts, bootstrap idempotently creates the candidate's private workspace and sends the candidate directly into it. Regional context is optional and can be completed later from the non-blocking Briefing prompt or Settings. Skipping regional context never blocks access to discovery or workspace features. Regional pricing remains disabled.
