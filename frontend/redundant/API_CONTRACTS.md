# Vardinal clean backend API contracts

All endpoints are authenticated unless stated otherwise. All candidate records are UID-scoped.

## Briefing

### `GET /api/briefings?horizon_days=30`
Returns summary counts, recommended actions, upcoming deadlines, applications, recent activity and source/coverage limitations. `horizon_days` is 1–90.

### `GET /api/briefings/summary`
Returns the compact summary and generation timestamp.

## Application Intelligence

### `POST /api/application-intelligence/plan`
Accepts opportunity fields, employer instructions, candidate/employer-supplied destination candidates, optional selected destination, and form/screening discovery flags. Returns a deterministic plan and persists an independent `application_preparation` work item.

### `POST /api/application-intelligence/resolve-destination`
Resolves supplied HTTPS portal destinations or explicitly supplied email destinations. Multiple unselected routes are ambiguous unless each is explicitly marked required or a route is selected. This endpoint does not fetch/crawl a URL.

## Work items

### `POST /api/work-items`
Creates a standalone work item. Supported kinds: `opportunity_inspection`, `application_form_inspection`, `screening_question`, `correspondence`, `application_preparation`, `email_draft`, `manual_application`.

### `GET /api/work-items?kind=...&limit=50`
Lists candidate-owned work items.

### `GET /api/work-items/{id}` and `PATCH /api/work-items/{id}`
Retrieve or update an owned item.

### `POST /api/work-items/{id}/associate`
Associates an independent item with an owned application. The operation updates both records transactionally when Firestore transactions are available.

### `POST /api/work-items/{id}/generate-answer`
Drafts a screening answer only from evidence/context supplied with the work item. Missing evidence returns `needs_candidate_input`.

## Application Studio

### `GET /api/applications/{id}/studio`
Returns the application head, latest immutable revision, plan, seven workspace descriptors, recent Studio events and approval integrity. When available, it includes `studio_configuration`: ordered and active workspace keys, recommended entry workspace, relevance reasons and an explicit guarantee that all seven workspaces remain accessible.

### `POST /api/applications/{id}/plan`
Builds and appends a new application revision containing the Application Plan, destination resolution and process classification. The source instructions and destination evidence are retained with the revision so the Studio can be recalculated later.

### `POST /api/applications/{id}/studio/reconfigure`
Recomputes the job-adaptive workspace configuration from the saved opportunity/instruction/destination evidence plus current associated form-inspection and screening-question work items. It appends a new revision only when the configuration, requirements or destination resolution materially changes. A changed revision invalidates prior approval, as required by the existing revision-integrity mechanism.

### `PUT /api/applications/{id}/materials`
Stores exact candidate-selected material identities and versions in a new revision. Approval is invalidated by the repository's existing revision mechanism.

### `PUT /api/applications/{id}/execution-preference`
Accepts `manual`, `ai_assisted`, `hybrid` or `delegated`. This is a preference only; it does not grant execution authority.

### `PUT /api/applications/{id}/requirements/progress`
Updates a known requirement status in a new revision.

### Screening endpoints
- `POST /api/applications/{id}/screening-questions`
- `POST /api/applications/{id}/screening-answers/{work_item_id}/generate`
- `PUT /api/applications/{id}/screening-answers/{work_item_id}`

### Authorisation
`POST /api/applications/{id}/authorisations` requires verified email, exact current approved revision, matching destination and explicit confirmation text. It records bounded permission only; it does not execute an action. Final `submit_application` scope is rejected because no verified final-submit adapter exists.

`POST /api/applications/{id}/authorisations/{authorisation_id}/revoke` revokes an active authorisation.

### Submission reporting
`POST /api/applications/{id}/submission-reports` records a candidate-reported event only. It does not mark employer receipt or verified submission.

`GET /api/applications/{id}/submission-history` returns authorisations and attempts.

## Correspondence

- `POST /api/correspondence`
- `GET /api/correspondence`
- `GET /api/correspondence/{id}`
- `PATCH /api/correspondence/{id}`
- `POST /api/correspondence/{id}/associate/{application_id}`
- `POST /api/correspondence/{id}/send` (requires verified email, connected Gmail, exact confirmation `SEND THIS CORRESPONDENCE`, and a URL-safe idempotency key)

Sent correspondence content is immutable through this API. Gmail sending uses the existing encrypted-token integration and send-reservation/idempotency store. Gmail acceptance is recorded as `sent`, but employer receipt remains `unknown`; uncertain send outcomes are not automatically retried. Inbox synchronisation is not implemented because the current OAuth integration requests the `gmail.send` scope only.

## Existing browser APIs retained

- `POST /api/browser/inspect`
- `POST /api/browser/fill`

Browser inspection now creates an `application_form_inspection` work item. Browser fill continues to populate only selected fields and never submits the form.

## Job-adaptive Studio behaviour

The Application Plan now returns `studio_configuration` with a process-specific ordered workspace list, active workspaces, relevance explanations and a recommended entry workspace. Direct-email applications prioritise materials and correspondence; ATS/employer-portal applications prioritise materials, screening and form work; combined routes include both correspondence and portal work. Unknown requirements do not automatically activate a workspace as if they were employer-required. Every workspace remains accessible regardless of relevance. Reconfiguration is explicit through the endpoint above; frontend navigation must consume the returned order/relevance fields to visibly switch the Studio.

## Profile-connected Application Studio additions

- `GET /api/applications/{application_id}/materials/cv-variants` reads the authenticated candidate's existing `/api/workspace/evidence-assets` library and ranks active CV variants using opportunity metadata. It never generates or edits a CV; selection remains candidate-controlled.
- `PUT /api/applications/{application_id}/materials` now validates each exact `asset_id` and `version_id` against the authenticated candidate's Firestore evidence library, checks asset category and active status, and stores canonical metadata/checksum. Client-supplied file references are discarded.
- `POST /api/applications/{application_id}/cover-letter/draft` generates only a cover letter from published Professional Record versions and optionally one exact candidate-selected CV version. It returns `needs_candidate_evidence` or `ai_unavailable` instead of fabricating content when required context/provider configuration is absent. The draft is saved as an application revision and is unreviewed until the candidate reviews it.
- `PUT /api/applications/{application_id}/cover-letter/draft` saves candidate edits/review state as a new application revision.
- `GET /api/applications/{application_id}/studio` now includes selected Profile materials and the cover-letter draft in its materials read model.

The existing Profile endpoints remain the source of truth: `/api/workspace/profile-records`, `/api/workspace/evidence-assets`, and `/api/workspace/evidence-assets/{asset_id}/versions`.
