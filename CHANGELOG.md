# Changelog

## v21.5.0 — Monochrome Brand Identity & Share Assets
- Created a custom standalone Vardinal emblem as a scalable SVG, rendered in warm ivory on warm graphite with no brass or colour gradients.
- Added browser favicon assets in SVG, ICO and 16/32/48px PNG sizes, plus an Apple touch icon and Android 192/512px and maskable icons.
- Added a web app manifest with the warm graphite theme and app icon declarations.
- Created a 1200×630 Open Graph/Twitter share preview in the black-and-white identity system.
- Integrated favicon, Apple, Android, Open Graph and Twitter metadata into the public landing page; replaced the placeholder text glyph with the actual vector mark.
- No API, authentication, database, candidate record or workflow changes.


## v21.4.0 — Editorial Workspace Design
- Replaced the prior multi-stylesheet workspace presentation with one dedicated `workspace.css` design system using Warm Graphite, ivory, stone and aged brass tokens.
- Rebuilt the workspace shell around a fixed 260px desktop sidebar, six precise primary destinations, contextual secondary routes and a compact six-item mobile bottom navigation with safe-area support.
- Added deep-linkable workspace routes for Briefing, Opportunities, Applications, Profile, Career and Settings, including application-specific Studio and Submission Proof paths.
- Added a dedicated editorial landing page and a split-screen authentication experience for account creation, sign-in, Google auth, secure email links and password recovery.
- Refined Briefing into a 60/40 attention-and-context composition, removed dashboard-style metric blocks from the first view and made its headline reflect recorded attention items.
- Standardized workspace inputs, focus states, buttons, row dividers, typography, scrollbars and scrollbar gutter alignment; added a drag-and-drop evidence upload zone with upload progress feedback.
- Preserved existing API/data contracts and the v21.3 six-destination navigation model. No destructive database migration.
- Validation: 213 tests passed, 3 subtests passed; Python compilation and frontend module syntax passed. Authenticated browser/device acceptance could not be completed in this execution environment; no production integrations or deployment are claimed.

## v21.3.0 — Six-Destination Navigation Architecture
- Replaced the 13-item primary workspace navigation with exactly six destinations: Briefing, Opportunities, Applications, Profile, Career and Settings.
- Added contextual secondary routes: Application Studio, Submission Proof and Browser Assistant under Applications; Preferences under Profile; Career Advice, Career Records and Integrity Checks under Career; Gmail and Global Coverage under Settings.
- Added a General Settings route with candidate-facing integration, privacy and account links; Firebase and Cloudinary remain infrastructure dependencies rather than candidate-connectable integrations.
- Added a contextual Global Coverage entry point from Opportunities while retaining operational diagnostics behind the existing API authorization boundary.
- Reorganized Briefing into Immediate Attention, Recommended Actions and Recent Developments using authenticated dashboard records, with explicit caveats for events not synchronized into Vardinal.
- Preserved all existing candidate data, APIs, evidence versions, application revision controls and submission records. No destructive migration.
- Validation: 212 tests passed, 3 subtests passed; Python compilation and frontend module syntax passed; six primary tabs, 14 route panels and no duplicate HTML IDs confirmed. Provider-backed and production/browser acceptance remain outstanding.

## v21.2.0 — Provider Integrity & Career Intelligence
- DNS-pinned public HTTPS transport for employer careers pages and robots checks; direct TCP connections are pinned to validated public DNS addresses.
- Structured source collector outcomes with partial progress accounting, failed/completed work units and observation completeness.
- Converted multi-query collectors to expose partial failures instead of reporting false healthy zero-result scans.
- Restricted detailed provider telemetry to trusted operators; candidate-facing source catalogue remains accessible.
- Refined Career Intelligence recommendations with evidence-linked next actions and explicit limitations.
- Introduced an architectural visual system and rebuilt advice cards while preserving all 13 workspace areas.
- Added opt-in provider and production acceptance harness.
- Validation: 212 tests passed, 3 subtests passed; live provider checks not run because provider configuration is absent; production service checks not run.


## 15.4.0 — Evidence Asset Foundation (local release candidate)
- Added logical evidence assets and immutable binary file-version records.
- Added SHA-256 integrity checks and a backend-independent storage interface with a local filesystem adapter.
- Added CV categorisation, logical variant metadata, version history, and candidate profile asset library.
- Added application CV asset/version reference columns while retaining `cv_variant_key`.
- Preserved ProfileRecord/ProfileVersion as the separate versioned profile snapshot system.
- Added compatibility mappings and retained legacy CandidateDocument/EvidenceItem projections during the transition.
- Firebase Storage adapter and production cutover remain deferred.


- Added MyJobMag Nigeria discovery across jobs, internships and graduate/internship keyword listings.
- Added robots.txt checks, conservative same-site listing extraction, original URL retention and daily cooldown.
- Added parser and metadata regression tests.
- Preserved the v13.4.4 TemplateResponse compatibility fix and performance improvements.

## 13.4.4 - Template compatibility and asynchronous scan release

- Corrected all five Jinja2 template responses to use the current Starlette/FastAPI `TemplateResponse(request, name, context)` calling convention. Removed `request` from the template context dictionaries to prevent `TypeError: unhashable type: 'dict'`.
- Preserved the performance and diagnostics work from 13.4.2, including per-request Firestore snapshot reuse, cheaper count operations, bounded dashboard working sets, slow-request logging and relational indexes.
- Preserved global Brave discovery (`country=ALL`) across web, LLM Context and news endpoints, with per-source cooldowns.
- Preserved the non-blocking scan interface: scans start through `/api/scan`, run outside the request handler, expose status through `/api/scan/status`, and update the dashboard without a full-page navigation.
- This release is verified by Python compilation, ZIP integrity checks and the automated test suite where dependencies permit. Live Firestore, Brave API and multi-process scan coordination are not claimed as tested.

## 13.4.1 - Discovery resilience and classifier opt-out

- Disabled optional OpenAI opportunity classification by default. It can be explicitly enabled with `ENABLE_AI_CLASSIFICATION=true`; AI application drafting remains independently configurable with `OPENAI_API_KEY`.
- Corrected Brave country targeting to use the documented uppercase `NG` country code across web, news and LLM Context requests.
- Expanded Brave API error logging to include response validation details, making future 4xx parameter errors diagnosable.
- Added regression tests for disabled-by-default classification and Brave country parameter casing.

## 13.4.0 - Brave discovery enrichment

- Added Brave LLM Context ingestion using pre-extracted page snippets and source metadata.
- Retained standard Brave Web Search for broad opportunity discovery.
- Added experimental Brave News Search with recruitment-signal filtering.
- Added independent per-source cooldowns, defaulting to 24 hours, to control request usage.
- Added Nigeria-targeted search locale, bounded result/context sizes, and graceful API failure handling.
- Kept OpenAI classification and evidence-based candidate scoring separate from Brave retrieval.

## 13.3.0 - Hybrid opportunity intelligence
- Added optional GPT-6 Luna interpretation for ambiguous opportunity classifications, with deterministic rules retained as the first pass.
- Added structured output validation, taxonomy checks, bounded in-process result caching, short timeouts and graceful fallback when the API is unavailable.
- Kept geographic eligibility and candidate-fit scoring deterministic. Remote or Africa-wide wording alone no longer confirms Nigerian eligibility; explicit country restrictions take precedence.
- Separated opportunity classification from candidate-fit scoring. AI classification never assigns a fixed fit score.
- Added candidate track preference weighting and retained evidence snippets for review.
- Added tests for ambiguous classification, strict geographic cases, structured output validation and API request construction.

# Changelog

## v21.4.0 — Editorial Workspace Design
- Replaced the prior multi-stylesheet workspace presentation with one dedicated `workspace.css` design system using Warm Graphite, ivory, stone and aged brass tokens.
- Rebuilt the workspace shell around a fixed 260px desktop sidebar, six precise primary destinations, contextual secondary routes and a compact six-item mobile bottom navigation with safe-area support.
- Added deep-linkable workspace routes for Briefing, Opportunities, Applications, Profile, Career and Settings, including application-specific Studio and Submission Proof paths.
- Added a dedicated editorial landing page and a split-screen authentication experience for account creation, sign-in, Google auth, secure email links and password recovery.
- Refined Briefing into a 60/40 attention-and-context composition, removed dashboard-style metric blocks from the first view and made its headline reflect recorded attention items.
- Standardized workspace inputs, focus states, buttons, row dividers, typography, scrollbars and scrollbar gutter alignment; added a drag-and-drop evidence upload zone with upload progress feedback.
- Preserved existing API/data contracts and the v21.3 six-destination navigation model. No destructive database migration.
- Validation: 213 tests passed, 3 subtests passed; Python compilation and frontend module syntax passed. Authenticated browser/device acceptance could not be completed in this execution environment; no production integrations or deployment are claimed.

## 13.2.0
- Added opportunity-type classification for internships, fellowships, graduate programmes, research opportunities, early-career programmes, part-time employment and full-time employment.
- Added internship and early-career search terms to configured discovery providers.
- Added opportunity-type filtering to the dashboard.
- Added opportunity type to opportunity/application CSV and Excel exports.
- Added regression tests to prevent junior analyst roles being incorrectly labelled as internships.

# Changelog

## v21.4.0 — Editorial Workspace Design
- Replaced the prior multi-stylesheet workspace presentation with one dedicated `workspace.css` design system using Warm Graphite, ivory, stone and aged brass tokens.
- Rebuilt the workspace shell around a fixed 260px desktop sidebar, six precise primary destinations, contextual secondary routes and a compact six-item mobile bottom navigation with safe-area support.
- Added deep-linkable workspace routes for Briefing, Opportunities, Applications, Profile, Career and Settings, including application-specific Studio and Submission Proof paths.
- Added a dedicated editorial landing page and a split-screen authentication experience for account creation, sign-in, Google auth, secure email links and password recovery.
- Refined Briefing into a 60/40 attention-and-context composition, removed dashboard-style metric blocks from the first view and made its headline reflect recorded attention items.
- Standardized workspace inputs, focus states, buttons, row dividers, typography, scrollbars and scrollbar gutter alignment; added a drag-and-drop evidence upload zone with upload progress feedback.
- Preserved existing API/data contracts and the v21.3 six-destination navigation model. No destructive database migration.
- Validation: 213 tests passed, 3 subtests passed; Python compilation and frontend module syntax passed. Authenticated browser/device acceptance could not be completed in this execution environment; no production integrations or deployment are claimed.

## 8.0.0  -  Intelligence briefing and candidate-controlled qualification

- Replaced the database-first home screen with a briefing-first dashboard: action queue, shortlist radar, application workspace, asset library, watchlist and portable exports.
- Added a dedicated Settings page for minimum fit score, career tracks, geography, visa sponsorship, local work-authorisation, relocation/hybrid willingness, unverified location handling, stale listing visibility, workspace mode and default application submission mode.
- Added evidence snippets extracted from vacancy text for Nigeria/Africa/worldwide location signals, country restrictions and visa sponsorship. The job detail/radar can show the source wording behind the eligibility signal.
- Added automatic shortlist qualification: fit threshold, selected tracks, recency, application state and location preferences are applied before roles reach the default radar.
- Added responsive mobile/desktop/adaptive presentation preference. Adaptive is the default.
- Added optional Firestore production change mirror, activated only when APP_ENV=production and Firebase credentials/project are configured. SQLite remains the transactional query database in this release; Firestore is a mirror, not yet a drop-in replacement for the SQL repository.
- Preserved explicit human review and final-submission authorization gates.

## 7.0.0
- Added multi-source discovery, ATS-aware form inspection/filling, multi-page progress, application audits, exports, candidate document vault and worker deployment support.

## 9.0.0  -  Candidate eligibility controls and responsive hardening
- Added optional candidate settings for country of residence, citizenship, immigration/residence status, countries with existing work authorisation, countries where sponsorship is needed, work-authorisation filtering approach, and relocation preference.
- Kept all immigration/work-permission details user-controlled and optional. The system does not infer legal eligibility or complete legal declarations.
- Applied configured authorisation-country and relocation preferences to shortlist filtering where the listing provides matching text signals.
- Hardened dashboard and settings layouts for narrow phones, tablets, desktop widths, long labels, navigation overflow, form controls, and reduced-motion preferences.
- Preserved manual application submission as the default and explicit approval as a hard gate.

## 11.0.0  -  Gmail application email
- Added Google OAuth 2.0 authorization with PKCE and minimal send-only Gmail access plus verified account identity.
- Added encrypted-at-rest OAuth token storage and refresh-token handling.
- Added Gmail connection management and recent send history.
- Added per-application direct email composition for approved applications, with tailored CV and cover letter PDF attachments.
- Added mandatory per-message approval phrase; no background or automatic sending.
- Added default BCC-to-self so a separate copy arrives in the connected Gmail Inbox; Gmail also retains the original in Sent.
- Added delivery records with Gmail message ID and timestamp.
- Documented Google Cloud OAuth setup, deployment secrets, HTTPS and private-workspace security requirements.

## 10.0.0  -  Candidate Intelligence Profile
- Added a persistent, editable candidate profile for identity, contact details, professional summary, skills, education, experience, projects, achievements, languages and career interests.
- Added `/candidate-profile` editor and linked it from Settings.
- Application drafting now consumes the saved candidate details alongside the existing evidence catalogue; existing verification warnings and constraints remain intact.
- `/api/profile`, application form packs and downloadable email drafts use the editable candidate contact details.
- Documented the distinction between an email draft export and actual Gmail sending. Gmail OAuth sending is implemented in v11.0.0.


## 11.1.0  -  Final alignment and operational hardening
- Added SQL database readiness check to `/health`.
- Added same-origin guard for state-changing browser requests.
- Added pre-send email intent persistence and `unknown` status for uncertain Gmail outcomes.
- Added Gmail send status to activity history.
- Aligned dashboard/settings/profile/Gmail navigation and responsive layouts.
- Rewrote deployment, architecture, data-flow, Gmail and database documentation to accurately describe production boundaries.


## 12.0.0 - Application-channel intelligence
- Added evidence-based application-channel classification: direct email, ATS, employer portal, external form, or unknown.
- Extracts an employer email only when the listing contains an explicit application instruction; generic contact addresses are not treated as application recipients.
- Stores channel, confidence, extracted recipient, and evidence on each opportunity and refreshes those fields on rediscovery.
- Displays the detected application method and evidence in the opportunity workspace; pre-fills Gmail recipient when extracted and warns when the method is not confidently direct email.
- Added focused classifier tests. Firestore-primary database migration is not included in this release; v11.1's SQLAlchemy database remains authoritative until the repository/data-access refactor is completed and validated.

## 13.0.0  -  Firestore-primary production backend
- Added explicit backend selection: SQLite for development, Firestore for production, PostgreSQL as an optional alternative.
- Added Firestore-backed session/query compatibility layer and primary Firestore collections for opportunities, applications, watchlists, discovery runs, documents and Gmail records.
- Moved candidate profile and preferences persistence to Firestore when Firestore is selected.
- Updated web startup, health checks and discovery worker to use the selected primary backend without silent fallback.
- Added relational-to-Firestore migration utility, deny-by-default Firestore rules and index manifest.
- Documented Firestore migration, deployment, backup, security and query-scaling limitations.

## 13.1.0 - Application quality controls

- Reworked application drafting to prioritise vacancy-specific reasoning and relevant candidate evidence over generic template copy.
- Added differentiated drafting instructions for CVs and cover letters, with strict factual preservation and attribution rules.
- Reworked screening-answer generation so each question receives an independent, evidence-grounded response or an explicit candidate-input request.
- Added editorial quality signals and approval blockers for generic language, missing concrete evidence, weak cover-letter length and prohibited dash punctuation.
- Clearly labels deterministic fallback drafts as starting points rather than finished bespoke applications.
- Standardised user-facing project copy to avoid em dashes and en dashes.


## v13.4.2 Performance and diagnostics

- Added per-request Firestore collection snapshot reuse to avoid repeatedly streaming the same collections for each query in a single request.
- Firestore count operations no longer hydrate Job/Application relationships that are not needed for counts.
- Bounded the dashboard working set to the top 1,000 matching opportunities before applying the shortlist presentation rules.
- Added slow-request logging for requests taking at least 750 ms, including method, path, and duration.
- Added relational indexes for active opportunity ordering/filtering and application status/update ordering.
- Corrected the Brave LLM Context test expectation to require global `country=ALL`, not unsupported Nigeria `NG`.
- Made Brave response handling compatible with successful lightweight transports/test doubles that do not expose an HTTP status attribute.

### Known limitation

The Firestore compatibility query layer still reads complete collections once per session/request and applies most filters in Python. This release reduces duplicate reads within a request but does not replace the compatibility layer with fully indexed Firestore repository queries. A larger dataset will still benefit from native Firestore query translation or a relational query backend such as PostgreSQL.

## 13.5.0 - UI refresh
- Reworked the visual system to a restrained black, white and neutral-grey product interface.
- Standardized navigation, typography, cards, forms, tables, detail pages and responsive layouts.
- Added server-rendered opportunity pagination with selectable page sizes and preserved filters.
- Kept existing backend workflows and application safeguards intact.


## 13.6.0 — Compensation Intelligence foundation

- Added structured compensation preferences to Search Rules: currency, period, minimum, target, preferred level, employment and consulting minimums, bonus, equity, benefits and negotiation preference.
- Added a deterministic advertised-compensation extractor and preference-overlap assessment.
- Added a Compensation Intelligence assessment card to opportunity detail pages.
- Undisclosed compensation and currency mismatches return Insufficient Data rather than a fabricated score or silent FX conversion.
- Market salary benchmarking, live exchange rates, net-pay estimation and dashboard aggregation remain future integrations.


## 14.0.0 — Integrity Release

- Replaced the single candidate profile form with a record index and modal editor for identity, summary, experience, achievements, projects, evidence and education.
- Added mutable working drafts and immutable published profile versions; applications reference published version IDs only. Published versions retain field-level diffs, and experience/achievement/project records can link published evidence-library items.
- Added application profile-version maps, deterministic SHA-256 integrity fingerprints, assessment/evidence snapshots, and audit diffs.
- Made published candidate records the source of truth for application generation; drafts do not feed application materials.
- Added deterministic opportunity deduplication, canonical records, preserved source references, earliest discovery and latest seen timestamps, canonical source attribution, and canonical URL normalisation.
- Added opportunity verification states with an append-only verification history and stale marking after 14 days without verification.
- Added rules-based requirement extraction, live evidence mapping with append-only mapping runs, explicit gap rows, profile-fingerprint-based stale mapping detection, and immutable application mapping snapshots.
- Added five-dimensional assessments: opportunity fit, evidence fit, eligibility, application readiness and categorical assessment confidence.
- Added Gmail transient-error retries with exponential backoff, token refresh on Gmail page access/send, Testing-mode expiry guidance, duplicate-send prevention and per-application send history.
- Enabled SQLite WAL mode, foreign keys and busy timeout; added automatic pre-migration daily SQLite backups and an idempotent v13.6.0 to v14.0.0 migration script.
- Added 26 integrity-focused tests, including route coverage; current suite: 75 passed plus 3 subtests.
- Firestore migration, AI features, salary benchmarking, new discovery sources and multi-user support remain out of scope.


## 15.0.0 — Coherence Release

- Locked navigation to Briefing, Opportunities, Profile and Settings; separated the decision-oriented Briefing from the paginated Opportunities catalogue.
- Moved Gmail into Settings → Integrations and added legacy redirects plus the new OAuth callback route.
- Added append-only application outcome events, confidence classifications and published-evidence relationships.
- Added reproducible application analytics by career track, discovery source, evidence strength and CV variant, plus transition timing and current-state distributions.
- Added explicit numerator/denominator and record drilldowns; missing outcomes are not treated as rejections.
- Added immutable opportunity compensation observations and application submission snapshots; skipped opportunities require explicit candidate disposition.
- Added before/after assessment snapshots and profile evolution deltas on profile publication.
- Added explicit and derived commitments, opportunity deadlines, overdue state and evidence-required completion.
- Added v14-to-v15 SQLite migration utility with verified backup and baseline labelling.
- Local validation: 107 passed, 3 subtests passed. No production deployment performed.

## 18.1.0-visual-polish — 15 November 2026

- Added a full product, architecture, security, intelligence, UX, accessibility and operations audit at `AUDIT.md`.
- Updated the root README to identify the v18.1.0 release candidate and its audit.
- Synchronized `VERSION` and the release manifest with the actual application version.
- Audit verdict: strong product foundation; not production-approved pending provider-backed, browser, accessibility and recovery acceptance.


## 19.0.0-product-integrity-intelligence-maturity — 15 November 2026

- Added exact-token opportunity search, cursor pagination, country and eligibility filters, source names, first/last-seen and content-change metadata.
- Added bounded country/source/freshness coverage telemetry and a 67-entry global source directory spanning six regions.
- Scheduled configured SmartRecruiters and Recruitee collectors and added environment configuration for both.
- Added Dream Company career-domain/ATS hints, explicit unverified identity status, explainable lexical role relevance and freshness labels.
- Added global coverage research, source-onboarding roadmap and explicit integration/coverage limitations.
- Local validation: 189 passed, 3 subtests passed. Provider-backed validation, Firestore deployment/backfill and browser acceptance remain outstanding.


## 20.0.0 — Global Source Network RC1

- Added Workable, Personio, Workday, BambooHR, Breezy HR, Teamtailor, Rippling and USAJOBS collectors.
- Improved SmartRecruiters pagination/detail retrieval and Ashby compensation data request.
- Expanded Dream Companies ATS detection.
- Reclassified source catalogue entries by actual integration mode.
- Added source integration setup guide and explicit provider/country coverage gates.


## 21.0.0 — Global Coverage Operations RC1

- Added shared employer directory resolution from public careers URLs across 12 ATS families.
- Added per-source durable health telemetry, configuration-aware status, latency, failure and vacancy/country sample metrics.
- Added country and role-category coverage gap diagnostics with explicit bounded-sample limitations.
- Improved Firestore cross-source duplicate identity using normalized employer, role and evidenced country/location.
- Added responsive authenticated Global Coverage workspace and 79-entry source directory.
- Added national API access readiness for USAJOBS, France Travail, EURES and Canada Job Bank.
- No production credentials, live provider validation, browser acceptance or deployment included.


## 22.0.0 — Global Onboarding & Opportunity Discovery RC1

- Added optional first-run onboarding for candidate-declared regional context, with a skip path.
- Added validated regional preferences for residence, citizenship, work authorisation, preferred markets, relocation, sponsorship, locale, timezone, currency and date conventions.
- Added candidate-facing company-site scanning for robots-permitted same-site career links, bounded sitemap discovery and explicit Schema.org JobPosting records, with bounded crawl limits and review-only storage.
- Added a new six-room-aligned landing page that explains the actual candidate-side product, lifecycle, trust principles and global coverage limitations.
- Added regional preference controls to the workspace and candidate-triggered company-site scan UI to Global Coverage.
- Regional pricing and billing remain disabled; production, provider, browser, legal and load acceptance remain outstanding.
- Local validation: 224 passed, 3 subtests passed.


## 22.1.0 — Candidate-First Workspace Flow RC1

- Changed verified sign-in completion to create/ensure the candidate's private workspace and route directly to the requested workspace destination; regional onboarding no longer blocks first access.
- Added explicit workspace readiness metadata to idempotent account bootstrap, including a compatibility path for existing accounts.
- Reworked regional onboarding as optional personalisation, with a one-click return to the workspace and a non-blocking Briefing prompt that can be dismissed.
- Moved company website opportunity discovery and candidate-submitted source suggestions from operator Global Coverage diagnostics into the candidate Opportunities room.
- Added candidate-facing `/api/v16/discovery/opportunities/scan-company` and `/api/v16/discovery/opportunities/suggest-source` routes; retained former employer-named routes as hidden compatibility aliases.
- Scoped company-site scan evidence under `users/{uid}/company_site_scans` instead of a shared top-level collection. Candidate-submitted source leads are clearly labelled as candidate discovery contributions in a shared review queue; no employer is contacted.
- Clarified that company registries, ATS resolution and public careers-page inspection are candidate discovery infrastructure, not employer-facing product features.
- Pricing and billing remain disabled.
- Local validation: 233 passed, 3 subtests passed; route count rechecked in release validation.
- Production identity-provider availability, email deliverability, cross-region authentication, browser acceptance and deployment remain outstanding.

## v22.2.0 — Regional Identity & Monochrome Brand System
- Enforced pure monochrome brand styling across all product HTML surfaces and updated brand assets/theme metadata.
- Added non-editable system regional identity with trusted-edge evidence only, unconfirmed fallback, append-only history for first confirmation, and read-only API.
- Kept regional preferences distinct from system identity and kept regional pricing disabled.
- Added explicit validation and deployment-certification boundaries.

## 22.3.0 — Global Access & Workflow Reliability RC1
- Added systematic ASGI acceptance coverage for all candidate-facing product pages and protected candidate API boundaries.
- Added release checks for static brand assets, security headers, authentication-flow affordances, regional identity immutability, submission-proof evidence levels, browser-assistant final-submit guardrails and route uniqueness.
- Revalidated the existing append-only application revision, approval, stage-transition and submission-proof workflow suite.
- Browser visual acceptance was attempted with system Chromium but blocked by the execution environment (`ERR_BLOCKED_BY_ADMINISTRATOR`); no browser certification is claimed.
- Live Firebase, Firestore Emulator, Cloudinary, Gmail OAuth/send, trusted ingress, ClamAV, browser egress proxy and Railway acceptance remain outstanding.

## 22.5.0 — Discovery Intelligence & Freshness
- Introduced explainable candidate-relative multi-signal discovery ranking.
- Added semantic role/skill matching, freshness decay, record-quality scoring, source corroboration and canonical URL/fingerprint primitives.
- Kept eligibility separate from professional fit and exposed ranking limitations.
- Updated candidate opportunity cards with inspectable intelligence details.


## 2026-11-15 — v22.8.0 Opportunity Sharing & Application Continuity

- Public shared opportunity pages now feature **Apply with Vardinal** and **Share** as their two primary actions.
- Added authentication-safe application continuation, preserving the originating opportunity across registration and email verification.
- Added authenticated create-or-resume application endpoint with deterministic idempotency and private share attribution.
- Added rejection of expired, revoked and inactive opportunity shares at application start.
- Applied no-store/no-referrer protections to public share and continuation pages.
