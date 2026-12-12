# Vardinal Application Intelligence & Studio — Finalization Report

## Completed in this engineering tranche

1. **Profile ↔ Application Studio integration**
   - Studio now uses the existing candidate-owned Firestore evidence repository used by `/api/workspace/evidence-assets`.
   - Material selection validates the authenticated user's exact asset and version, active status, category compatibility, and immutable SHA-256 metadata.
   - Client-supplied file references are discarded; the API stores canonical library metadata instead.
   - CV variant recommendations read existing candidate-uploaded CV variants and are candidate-controlled. No CV generation or modification endpoint exists.

2. **AI cover-letter generation**
   - Added `POST /api/applications/{application_id}/cover-letter/draft`.
   - It uses published Professional Record versions and optionally one exact selected CV version as evidence.
   - It generates a cover letter only. The CV is never rewritten, regenerated, or edited.
   - If candidate evidence or AI configuration is missing, it returns a non-generated status rather than fabricating a letter.
   - Drafts are saved in an immutable application revision with source provenance and candidate-review state.
   - Added `PUT /api/applications/{application_id}/cover-letter/draft` for candidate edits and review. Edits create a new application revision and invalidate earlier approval.

3. **Studio read model**
   - `GET /api/applications/{application_id}/studio` now exposes selected materials and the cover-letter draft alongside the seven dynamically composed workspaces.

4. **API contracts and tests**
   - Added route contract tests and tests for published-record grounding and CV-only recommendation behaviour.

## Verified locally

- `python -m compileall -q app` — passed.
- `pytest -q app/tests/test_application_intelligence_and_briefing.py app/tests/test_clean_router_contracts.py` — 22 passed.
- Final patch `git apply --check` against a freshly extracted and normalized Vardinal source archive — passed.

## Deliberately not represented as production-complete

- **Gmail inbox synchronisation:** the installed OAuth flow was built around sending. Inbox access requires additional Gmail read-only scopes, a reconnect/consent migration, sync cursors, message/thread normalisation, revocation handling and staging validation. Sending is integrated; inbox sync is not.
- **Employer destination discovery:** the current planner resolves supplied destination evidence and ATS types. It does not yet autonomously crawl employer careers sites. A safe crawler needs SSRF-resistant DNS/IP and redirect checks, domain provenance, bounded fetches, robots/terms handling, source snapshots and external integration tests.
- **Delegated final submission:** still disabled. The browser adapter explicitly avoids the final Submit action and there is no verified per-ATS submit adapter. Enabling it without adapter-specific tests, destination binding, exact revision approval, idempotency and preflight evidence would be unsafe.
- **Live staging validation:** requires the owner's Firebase/Firestore, Cloudinary, Gmail OAuth and browser-egress configuration. Those credentials and external systems are not available in this local engineering session.

## Production release gate

Before deploying, run the patch in a staging clone and execute:

```bash
python -m compileall app
pytest -q app/tests/test_application_intelligence_and_briefing.py app/tests/test_clean_router_contracts.py
```

Then validate with real candidate accounts that one user's assets cannot be selected by another, historical versions remain immutable, publishing a Professional Record is required before AI use, every application revision invalidates stale approval, Gmail send outcomes remain idempotent, and browser inspection/fill sessions remain isolated by user and employer host.

The implementation is ready for staging integration testing. It is not honest to call Gmail inbox sync, autonomous destination crawling, or delegated final submission production-complete until their external dependencies and safety tests exist.
