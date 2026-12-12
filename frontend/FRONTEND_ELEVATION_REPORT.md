# Vardinal Frontend Elevation

## What changed
- **One design system**: `static/css/vardinal/system.css` (tokens, shell, components, states, responsive). The nine near-identical page stylesheets are now thin, page-specific compositions. `index.html` now uses `briefing.css`; `pages/index.css` and the unused `css/vardinal/app.css` were removed.
- **Self-hosted fonts** (`static/fonts`): Instrument Serif (display), Inter (UI), JetBrains Mono (IDs, hashes). No Google Fonts requests.
- **Paper surfaces**: Porcelain "paper" marks what the candidate authors or signs (cover letter, answers, messages, approval record). Everything else is Obsidian.
- **New shared modules**: `ui.js` (icons, accessible modal with focus trap and Escape, confirm dialog, skeletons, empty states). `api.js` now turns server errors into readable messages and adds branded loading and retry states.
- **Pages**: each has its own composition (editorial Briefing, search-led Explore, reading-oriented Opportunity, portfolio Applications, workbench Studio, two-pane Correspondence, vault Profile, quiet Settings).

## Behaviour improvements (no endpoint changes)
- Studio: requirement status now shows its real value and saves on change; selected CV and version are pre-selected; approval button enables only when phrase and stage are valid; filled fields show "Filled, not submitted"; submission ladder shows a state only when evidence exists.
- Applications: "Associate" uses an application picker instead of a pasted ID.
- Correspondence: application picker, sent messages read-only, inline send confirmation, `?compose=1&application_id=` and `?open=` deep links.
- Profile publish and Gmail disconnect use explanatory confirmation dialogs.
- Sign-in prompt preserves the page you were on via `next`.

## Please verify with the backend
1. Correspondence save on an existing draft sends `to` and `application_id` in the PATCH. If the API rejects them (400/422) the UI falls back to subject and body only.
2. Screening cards read `word_limit`, `format_requirement`, `missing_information` and `context.candidate_context` if present, otherwise they are hidden.
3. Submission ladder reads status strings containing "accepted", "verified", "acknowledg".
4. `workspace.css` and `monochrome.css` in `static/` were left untouched in case other templates use them.

Not changed: auth logic, API contracts, Firebase integration, routes.

## Navigation
Six destinations: Briefing, Explore, Applications, Correspondence, Profile, Settings. Career Advice appears nowhere.

## Features built on the existing backend
- **Dream Companies** (Explore): list, add, pause/resume (`PATCH /api/dream-companies/{id}` with `{enabled}`), remove, matches, keyword intelligence, history. Never affects fit ranking.
- **Company Discovery** (Explore > Companies): `GET /api/discovery/companies` (falls back to `/employers`), `GET /api/discovery/companies/{id}`, `POST /api/discovery/employers/discover`, `POST /api/discovery/opportunities/scan-company`, and "Add to dream companies".
- **Integrity checks** (Opportunity Detail): employer identity, employer verification and eligibility policy from `/api/intelligence/*/{opportunity_id}`. Each block shows only if the backend returns data.
- **Global coverage** (Settings): `/api/discovery/coverage`, `/api/discovery/companies/coverage/summary`, `/api/discovery/source-catalog`, with a clear "bounded sample, not a census" notice.
- **Submission proof** badges on Applications; **Audit trail** in Studio > Submission & Tracking.

## Backend contracts to finish (frontend is already coded to them)
1. **Opportunity history**: `GET /api/discovery/opportunities/{id}/history` returning `{observations:[{observed_at, summary|change, status}]}`. The "Listing history" section appears automatically once it exists.
2. **Audit trail**: `GET /api/applications/{id}/audit-trail` returning `{events:[{occurred_at, category (revision|approval|submission|message), title, detail}]}`. Until it exists the Studio composes a timeline from `/api/candidate/applications/{id}/revisions`, `/submission-history`, `/api/correspondence?application_id=` and the current approval.

## Assumed field names (all tolerant; adjust if they differ)
- Companies/employers: `id, name, website|domain, ats_provider, opportunity_count`.
- Discover request: `{name}` or `{website_url}`. Scan request: `{company_id, website_url}`. Dream add: `{name, career_page_url, keywords}` (see `addPayload()`).
- Coverage: `countries|country_distribution`, `sources|source_distribution`, `freshness`; catalog items `{name, status|enabled}`.

## Public and account pages (new templates)
| Template | Suggested route | Notes |
|---|---|---|
| `landing.html` | `/` for signed-out visitors (or `/welcome`) | Static, no JS |
| `trust.html` | `/trust` | Product behaviour, not a legal policy |
| `forgot-password.html` | `/forgot-password` | Request mode, and reset mode for `?mode=resetPassword&oobCode=`. Point Firebase's password-reset action URL here |
| `verify-email.html` | `/verify-email` | Sign-up now redirects here; resend has a 60s cooldown |
| `404.html`, `error.html` | your error handlers | |
`auth.html` now sends "Forgot password?" to `/forgot-password`. Its sign-in logic is otherwise unchanged.

## Not built (no contract, or needs a decision)
Onboarding (`/api/onboarding`), account deletion (`/api/account/deletion-request`), opportunity share links, and legal Terms/Privacy text, which needs your counsel.

## Round 4: auth, onboarding, sharing, deletion, public site

### Authentication (email+password, Google, passwordless link)
- **Full name is mandatory** at signup (also before sending a signup email link). It is validated in the browser, written to the Firebase profile with `updateProfile`, and sent to `POST /api/bootstrap` as `display_name` and `full_name`. **Backend still needs to validate and persist it.**
- Password minimum 12, confirm match, inline field errors, show/hide toggle, friendly Firebase error messages.
- Bootstrap now calls `/api/bootstrap` (it was `/api/v16/bootstrap`). `/api/v16/client-config` is unchanged because it is in your route list.
- After verification the user goes to `/onboarding` when bootstrap returns `onboarding_required`, `needs_onboarding`, `onboarding_completed:false` or `is_new:true`; otherwise to `next` or `/briefing`. Adjust that flag name to whatever `/api/bootstrap` really returns.

### Onboarding (`onboarding.html`, route `/onboarding`)
Three skippable steps: work areas, country and relocation, optional CV. Saves via `PATCH /api/preferences` and `POST /api/workspace/evidence-assets`, then best-effort `POST /api/onboarding {completed:true}` (adjust to the real contract).

### Share links
- Modal on Opportunity Detail, "Shared links" manager in Explore, public page `share.html`.
- Public URL form: `/share/{opportunity_id}/{token}` (or `/share/{token}?o={id}`) because the public read endpoint needs both. If your create call returns a `url`, that is used instead. **Route `/share/{path}` to `share.html`.** If you want token-only URLs, add a token-only public read endpoint.
- Rich link previews (WhatsApp, LinkedIn) need server-rendered OG tags for share URLs.

### Account deletion
Settings > Privacy & data. Phrase-confirmed `POST /api/account/deletion-request` (body assumed `{confirmation, acknowledge}`), with a status panel (pending, processing, completed, failed) read from `GET /api/account/deletion-request` if it exists.

### Public site, SEO, GEO and AEO
- **Generator**: `python tools/build_public_pages.py` rebuilds `landing`, `how-it-works`, `opportunities`, `faq`, `trust`, `contact`, `privacy`, `terms`, `cookies`, `learn` and five guide pages, plus `static/seo/robots.txt`, `sitemap.xml`, `llms.txt`. Edit copy in `tools/site_content.py`. **Set your real domain**: `VARDINAL_SITE_URL=https://yourdomain.com python tools/build_public_pages.py`.
- **Serve these at the site root**: `/robots.txt`, `/sitemap.xml`, `/llms.txt` (from `static/seo/`).
- **Routes to add**: `/` (landing for signed-out visitors), `/how-it-works`, `/opportunities`, `/faq`, `/trust`, `/contact`, `/privacy`, `/terms`, `/cookies`, `/learn`, `/learn/{slug}`, `/forgot-password`, `/verify-email`, `/onboarding`, `/share/...`. Template names match the route (for example `learn-dream-companies.html`).
- **SEO**: unique title, description, canonical, Open Graph and Twitter tags per page, a generated 1200x630 share image, manifest and icons, skip link, one H1 per page, semantic landmarks.
- **AEO**: every page opens with an answer-first summary, headings are question-shaped where natural, and FAQs are real `<details>` content with `FAQPage` JSON-LD.
- **GEO**: `llms.txt`, AI-crawler-friendly `robots.txt` (private app routes and share tokens are disallowed), consistent entity naming, `Organization`, `WebSite`, `SoftwareApplication`, `HowTo`, `TechArticle` and `BreadcrumbList` markup.
- **Footer**: brand, tagline, description and CTA, with Product, Resources, Company, Legal and Account columns.

### Before launch
1. **Legal pages are drafts** with bracketed placeholders ([Legal entity name], retention periods, providers, governing law, minimum age). A visible banner shows until `LEGAL_DRAFT = False` in `site_content.py`. Have counsel review.
2. **Confirm contact addresses** (`hello@`, `support@`, `privacy@vardinal.com` are placeholders).
3. Landing copy makes no pricing, user-count or outcome claims. Keep it that way unless they are true.
4. Real ranking needs content over time: publish country and role guides once coverage data supports them.

### Responsive
All pages were audited for horizontal overflow at 320, 360, 390, 430, 768, 1024 and 1440px with no overflow found. Inputs are 16px on mobile (no iOS zoom), touch targets are 44px on touch devices, safe-area insets are respected, and the viewport uses `viewport-fit=cover`.

## Round 5: Alerts (frontend ready, backend to build)

**Settings > Notifications** (`settings.js`) saves through the existing `PATCH /api/preferences` under a new `notifications` object, and reads it back from `GET /api/preferences`:
```
notifications: {
  email_enabled: true,
  digest_frequency: "weekly" | "daily" | "off",
  dream_company_matches: "instant" | "digest" | "off",
  deadlines: true,
  stalled_drafts: true,
  paused: false
}
```
Until the backend accepts this field the Save button will show an error (or silently drop it if extra fields are ignored). Defaults when absent: enabled, weekly, instant, deadlines and stalled drafts on.

**Email templates** (`templates/emails/`, Jinja2, inline-styled): `_base.html`, `dream_match.html`, `digest.html`. Variables are documented at the top of each file. Every email links to `{{ manage_url }}` (Settings > Notifications) and `{{ unsubscribe_url }}`.

**One-click unsubscribe** (`unsubscribe.html`, route `/unsubscribe?token=...`): public page that calls `POST /api/notifications/unsubscribe` with `{token}` and tells the user the real outcome.

**Backend checklist**
1. Store `notifications` on the preferences record.
2. Scheduled job for: new dream-company match, deadline within N days, draft untouched for N days, weekly/daily digest.
3. Send via your email provider using the templates; record what was sent to avoid duplicates.
4. Signed per-user unsubscribe token, and the public `POST /api/notifications/unsubscribe` endpoint.

## Account menu and sign-out
The sidebar account block (and an avatar button in the mobile top bar) opens a menu: Profile, Settings, Notifications, Guides and help, and Sign out. Sign-out calls Firebase `signOut`, clears session storage and returns to `/auth?mode=login`. Implemented in `shell.js` and `signOutUser()` in `api.js`.

## Round 6: Pricing and billing
See `docs/PRICING_AND_ENTITLEMENTS.md` (plans, limits, regional prices, backend duties) and `docs/FRONTEND_API_CONTRACT.md` plus the generated `docs/FRONTEND_API_USAGE.md` (every API the frontend calls, flagged against your 104 routes). Regenerate with `python tools/extract_api_usage.py`.

## Round 7: Access codes, Studio, mobile
- Settings > Plan & billing: access-code redemption (`POST /api/billing/redeem`), limits table aligned to real endpoints (see docs).
- Application Studio: journey bar (Preparing to Acknowledged), readiness checklist, requirements grouped by priority, application packet with locked versions and fingerprints, approval-impact guards (a confirm before any change that clears approval), "Needs re-approval" state, per-answer review flow, and submission proof upload with preserved hash.
- Mobile minimalism: landing, auth, pricing, footer and app pages show headline, one action and the essential content; explanatory text, previews and repeated calls to action are hidden on phones.

## Round 8: your frontend as the base
Merged your changes (Paddle initialisation, async scan polling in Explore, PATCH onboarding, manifest, `getClientConfig`) and kept them.
- **Persistent shell**: navigation swaps only the content. Sidebar, top bar, account menu and plan chip stay. Back/forward works. Direct loads still work.
- **Session expiry**: silent sign-out and redirect to sign-in. No unauthorised errors shown.
- **Mobile**: five-item bottom nav (Correspondence labelled in full). Settings is in the account menu. Refresh button hidden. Applications and Profile summaries hidden on phones.
- **Studio sets itself up** from the listing; "Configure plan" became "Adjust setup". HTML never shows in Overview.
- **Opportunity Detail**: description rendered as formatted text, employment-type fallback, careful integrity-check display.
- **Professional Record**: fields per record type; Evidence type removed; Certification added.
- **Pricing**: one catalogue, two presentations. `/pricing` is the public acquisition page for visitors and "Your subscription" inside the workspace for signed-in users.
- **Auth messages** appear above the form.
