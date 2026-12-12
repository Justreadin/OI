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

## C. Limited operations (must return the 402 quota error when over limit)
Scans (`POST /api/discovery/run`), AI drafts (`cover-letter/draft` POST, `screening-answers/.../generate`, `work-items/.../generate-answer`, `application plan`), adding a dream company, uploading a CV or evidence file, sending a correspondence email, creating a share link.

## D. Page routes the host must serve
`/` (landing when signed out), `/pricing`, `/how-it-works`, `/opportunities`, `/faq`, `/trust`, `/contact`, `/privacy`, `/terms`, `/cookies`, `/learn`, `/learn/{slug}`, `/auth`, `/forgot-password`, `/verify-email`, `/onboarding`, `/briefing`, `/explore`, `/opportunity`, `/applications`, `/application-studio`, `/correspondence`, `/profile`, `/settings`, `/share/{opportunity_id}/{token}`, `/unsubscribe`, `/404`, `/error`. Serve `/robots.txt`, `/sitemap.xml`, `/llms.txt` from `static/seo/`.
