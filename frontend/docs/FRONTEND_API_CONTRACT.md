# Frontend API contract

Everything the frontend calls, what it expects back, and what is not yet in your 104 registered routes.

- **Generated inventory**: `docs/FRONTEND_API_USAGE.md` (regenerate with `python tools/extract_api_usage.py` after any change). It flags every call that is not in `docs/openapi_paths.txt`.
- **Auth**: every `/api/*` call sends `Authorization: Bearer <Firebase ID token>`, except the public ones marked below.
- **Errors**: JSON `{"detail": "text" | [{"loc","msg"}] | {"code",...}}`. The frontend turns these into readable messages. Quota errors: see `PRICING_AND_ENTITLEMENTS.md`.
- **Tolerance**: list responses may be `{records|items|<name>: []}`; the frontend reads several common keys. Tighten these once your real shapes are confirmed.

## A. Not registered yet: add these (or tell me to change the frontend)

| Method and path | Purpose | Request | Response |
|---|---|---|---|
| `GET /api/billing/subscription` | Current plan, status and usage | none | `{plan_id:'trial'\|'plus'\|'pro'\|null, status:'none'\|'trialing'\|'active'\|'past_due'\|'cancelled'\|'expired', trial_ends_at, current_period_end, cancel_at_period_end, billing_interval, billing_country, currency, price_amount, provider, entitlements:{<resource>:{limit}}, usage:{<resource>:{used,limit,period:'day'\|'month'\|'active'\|'trial',resets_at}}}` |
| `GET /api/billing/plans?billing_country=XX` | Public regional catalogue (works signed out) | query | `{region, detected_country, currency, provider:'paystack'\|'paddle', pricing_version, plans:[{id:'plus'\|'pro', prices:{monthly:{amount},quarterly:{amount},annual:{amount}}}]}` |
| `POST /api/billing/trial` | Start the 7-day trial (once per account) | `{}` | subscription object |
| `POST /api/billing/checkout` | Start paid checkout | `{plan_id, billing_interval:'monthly'\|'quarterly'\|'annual', billing_country, billing_region, force_provider?}` | `{provider, checkout_url}` (frontend redirects) |
| `POST /api/billing/portal` | Payment method and invoices | `{}` | `{url}` (opens in a new tab) |
| `POST /api/billing/redeem` | Redeem an access code | `{code}` | subscription (`source:'access_code'`) |
| `POST /api/billing/cancel` | Cancel at period end | `{at_period_end:true}` | subscription |
| `POST /api/billing/resume` | Undo cancel | `{}` | subscription |
| `GET /api/referrals/me` | Invite link and stats | none | `{code, url, days_per_referral:7, invited, converted, days_earned}` |
| `POST /api/notifications/unsubscribe` | Public one-click unsubscribe | `{token}` | `204` or `{ok:true}` |
| `GET /api/applications/{id}/audit-trail` | Unified application audit trail (optional; falls back to composing revisions, submission history, correspondence) | none | `{events:[{occurred_at, category:'revision'\|'approval'\|'submission'\|'message', title, detail}]}` |
| `GET /api/discovery/opportunities/{id}/history` | Listing history (section hidden if absent) | none | `{observations:[{observed_at, summary, status}]}` |
| `POST /api/discovery/employers/discover` | Discover an employer | `{name}` or `{website_url}` | any |

Also add a **`notifications`** object to `GET/PATCH /api/preferences`: `{email_enabled, digest_frequency:'weekly'|'daily'|'off', dream_company_matches:'instant'|'digest'|'off', deadlines, stalled_drafts, paused}`.

`POST /api/bootstrap` body: `{display_name, full_name, referral_code?}`. Return `onboarding_required:true` (or `needs_onboarding`, `is_new`) for new users so they are sent to `/onboarding`. It should create the trial. `full_name` must be validated and stored.

## B. Registered routes: shapes the frontend assumes
| Route | Frontend reads |
|---|---|
| `GET /api/briefings?horizon_days=30` | `summary{active_applications, applications_needing_attention, open_commitments, upcoming_deadlines}`, `recommended_actions[]`, `upcoming_deadlines[]`, `applications[]`, `recent_activity[]` |
| `GET /api/discovery/opportunities` | `opportunities[]`, `has_more`, `next_cursor`; fields `id,title,company,location,workplace_type,description,fit_score,eligibility,dream_company_id?` |
| `POST /api/discovery/run` | Scan trigger. Body `{query?, country_code?}`. Reads `new_count`. Must apply the `scans` quota |
| `GET /api/dream-companies` | `companies[]` with `id,name,career_page_url,enabled|status,keywords[],matched_count,applied_count,created_at,last_checked_at` |
| `POST /api/dream-companies` | `{name, career_page_url, keywords[]}` |
| `PATCH /api/dream-companies/{id}` | `{enabled:boolean}` |
| `GET /api/dream-companies/{id}/matches` | `matches[]` with `opportunity_id,title,location,matched_keywords[],unmatched_keywords[],discovered_at,application_id` |
| `GET /api/dream-companies/{id}/history` | `events[]` with `type(added\|paused\|resumed\|matched\|applied),occurred_at,title` |
| `GET /api/discovery/companies`, `/companies/{id}`, `/employers` | list `employers\|companies[]` with `id,name,website,ats_provider,opportunity_count`; detail: scalar fields shown as "Recorded details" |
| `GET /api/discovery/coverage`, `/companies/coverage/summary`, `/source-catalog` | countries, sources, freshness distributions; catalogue items `{name,status\|enabled}` |
| `GET /api/intelligence/employer/{id}`, `/employer-verification/{id}`, `/eligibility-policy/{id}` | Scalar fields plus the first array; each block hidden when empty. (Called from `opportunity.js`, which builds the URLs dynamically, so they are not in the generated list.) |
| `POST /api/discovery/opportunities/{id}/share` | `{expires_in_days}` -> `{url?\|token, expires_at}`; public URL form `/share/{opportunity_id}/{token}` |
| `GET /api/discovery/opportunities/{id}/share/{token}` | **Public, no auth.** Opportunity snapshot (title, company, location, description, deadline, source_url, snapshot_at) |
| `GET /api/discovery/share-links`, `DELETE /api/discovery/share-links/{id}` | `links[]` with `id,opportunity_id,title,created_at,expires_at,view_count?` |
| `POST /api/discovery/share/{token}/apply` | -> `{application_id}` |
| `GET/POST /api/account/deletion-request` | GET `{status:'pending'\|'processing'\|'completed'\|'failed', requested_at}`; POST `{confirmation:'DELETE MY ACCOUNT', acknowledge:true}` |
| `POST /api/onboarding` | `{completed:true}` (best effort) |
| `GET /api/candidate/applications?limit=100` | served by `/api/candidate/{domain}`; `records[]` with `id,title,employer,status,revision_number,updated_at,submission_status` |
| Studio, correspondence, profile, work-items, evidence, Gmail, preferences | As used in the original frontend; see the generated usage file for exact paths |

## C. Limited operations (return the 402 quota error, or a 403 with a clear limit message)
See the table in `PRICING_AND_ENTITLEMENTS.md`: discovery and company-site scans, browser inspections, AI cover letters, screening answers, plans, assessments and email drafts, dream companies, share links, profile records, CV and evidence uploads, and Gmail sends.

## C2. Studio calls added in this round
Submission proof: the frontend uploads the file with `POST /api/workspace/evidence-assets` (category `supporting`) and then sends `evidence:{asset_id, version_id, filename, sha256}` inside `POST /api/applications/{id}/submission-reports`. Return that `evidence` object on each attempt in `GET /api/applications/{id}/studio` (`submission.attempts[]`) so the proof can be listed and opened. Approval state: `integrity.approval_current` (true only for the exact current revision) and `integrity.approval_status` (use a value containing `approved`, `stale` or `superseded` after a change so the UI can say "Needs re-approval"). Screening answers: `answer_status` containing `reviewed` (and not `needs`) or `candidate_reviewed:true` marks a reviewed answer. Cover letter: `payload.cover_letter_draft.candidate_reviewed`. Requirements: `classification` (`required`, `recommended`, `optional`).

## D. Page routes the host must serve
`/` (landing when signed out), `/pricing`, `/how-it-works`, `/opportunities`, `/faq`, `/trust`, `/contact`, `/privacy`, `/terms`, `/cookies`, `/learn`, `/learn/{slug}`, `/auth`, `/forgot-password`, `/verify-email`, `/onboarding`, `/briefing`, `/explore`, `/opportunity`, `/applications`, `/application-studio`, `/correspondence`, `/profile`, `/settings`, `/share/{opportunity_id}/{token}`, `/unsubscribe`, `/404`, `/error`. Serve `/robots.txt`, `/sitemap.xml`, `/llms.txt` from `static/seo/`.

## E. Round 8 additions

**Session handling.** On any `401` the frontend retries once with a fresh Firebase token. If it is still `401`, or Firebase reports no user, it signs out quietly and redirects to `/auth?mode=login&reason=expired&next=<page>`. No error toast or log is shown. Backends should return `401` (not `403`) for missing or expired tokens.

**Client config.** `GET /api/v16/client-config` may include `paddleClientSideToken` and `paddleEnvironment` (`sandbox` or `production`). The pricing page initialises Paddle.js from them so `_ptxn` links open checkout.

**Onboarding.** `PATCH /api/onboarding` with `{completed:true}` (as in your modified frontend).

**Professional Record.** `POST /api/workspace/profile-records` sends `{record_type, title, content}`. `record_type` is now one of `experience, education, certification, project, achievement, summary, identity` (`evidence` is gone, evidence has its own library). `content` is an object of that type's fields plus a plain-language `text` string composed from them so drafting keeps working from one readable value:
- experience: `title, organisation, location, employment_type, start (YYYY-MM), end (YYYY-MM), current, description`
- education: `institution, qualification, field, start_year, end_year, expected, grade, description`
- certification: `name, issuer, issued (YYYY-MM), expires (YYYY-MM), no_expiry, credential_id, credential_url`
- project: `name, role, link, start, end, description`
- achievement: `title, context, date (YYYY-MM), description`
- summary: `text` &nbsp; identity: `headline, location, contact_email, links`
Make sure `certification` is accepted by the record-type enum. List responses should include `content` (or `current_version.content`) so rows can show institution, dates and so on.

**Studio sets itself up.** When a plan has no requirements or an unknown process, Studio calls `POST /api/applications/{id}/plan` once per session with `instructions` = the listing description as plain text, `destinations` = the listing link as an **unselected** candidate (`source:'opportunity_listing'`), `selected_destination_url:null`, then `POST /api/applications/{id}/studio/reconfigure`. It needs `revision.payload.opportunity.{description,url|original_listing_url|employer_careers_url,location,employment_type}`. The candidate can confirm the listing link as the destination in one click, or open "Adjust setup" to edit anything. Vardinal still never invents a destination.

**Rich text.** Descriptions may arrive as HTML, escaped HTML (`&lt;p&gt;`, `\u003cp\u003e`) or plain text. The frontend decodes, sanitises (small allow-list) and renders them, and strips tags for short fields such as Overview text and card previews. Fixing the escaping at ingestion is still worthwhile.

**Backend follow-ups found while testing Opportunity Detail**
1. Extract `employment_type` from the listing (a listing that says "Employment type: Intern" should return Intern). The frontend shows a labelled fallback from the text until you do.
2. Extract explicit work-authorisation requirements (for example "Authorized to work in the United States") into the eligibility policy. Leave sponsorship unresolved unless stated. The frontend shows "Sponsorship: Not established" when the policy has none.
3. Keep employer verification honest: `insufficient_evidence` with low confidence is displayed as such, with the note that a job board or ATS hosting a listing does not show employer authorisation.
