# Vardinal pricing, plans and entitlements

Single source on the frontend: `static/js/vardinal/pricing-data.js`. The backend is authoritative and may override any value through `GET /api/billing/plans`. **Every limit must be enforced server-side.**

## Decision in one paragraph
Seven-day no-card trial, then two paid plans, **Plus** (most people) and **Pro** (intensive searches). Same product, same quality, same features in every country and on every plan. Plans differ only by **capacity on things that cost real money or invite abuse** (scans, AI, monitoring, storage, email). Core trust features and a user's own data are never limited. Prices follow local purchasing power and stay fixed per subscriber. Nigeria bills in NGN through Paystack, everywhere else through Paddle. Referrals ("you both get 7 days") and share links are the distribution engine.

## Why this shape (research summary)
- **Competitors**: Teal+ about $29/month with weekly and quarterly options, Huntr Pro about $40/month, Jobscan about $49.95/month, Careerflow about $24/month. Most competitors have a free tier; Vardinal's answer is a generous trial plus a permanent Basic state that keeps users' data (so there is no hard wall and no data hostage). Sources: tealhq.com/post/teal-vs-huntr, theaicareerlab.com/blog/teal-vs-huntr-vs-jobscan-vs-resumeio-2026, scoutify.com/blog/huntr-review, jobmentis.com/en/job-search-tools-cost.
- **Job searches are episodic (about 3 to 6 months)**, which is why competitors sell weekly or quarterly. Annual alone is a poor fit for many candidates, so Vardinal offers **monthly, 3 months (about 15% off) and annual (2 months free)**. Set `enabled:false` on the quarterly interval in `pricing-data.js` to remove it.
- **Trial model**: ChartMogul/Poyar 2026 benchmarks put no-card trials at roughly 4 to 6% median (10 to 15% great) and card-required trials near 25 to 35%, but card-required trials cost far more signups (userpilot.com/blog/free-trial-conversion-rate). For a new, unknown product, in a market where card friction is high, **no-card trial** is the right trade. Revisit once there is brand trust and usage data.
- **Payments**: Paddle is a merchant of record with 30+ payment currencies and country-specific price overrides, at 5% + $0.50 per transaction (developer.paddle.com/concepts/sell/supported-currencies, /build/products/offer-localized-pricing, paddle.com/pricing). Paystack supports plans with hourly to annual intervals (including quarterly), card and direct debit in Nigeria, and a plan_code on transaction initialize (paystack.com/docs/payments/subscriptions). Paddle's fixed $0.50 is heavy on very small tickets, which is another reason Nigeria stays on Paystack.

## Plans and limits
Never limited on any plan (architectural invariants): opportunity search and browsing, applications, the full Application Studio including manual work, manual form filling and external submission, immutable revisions, exact evidence version locking, revision-bound approvals, submission proof, candidate-controlled correspondence linked to applications, data export and account deletion. There is no auto-submit on any plan.

Limits map one-to-one to backend endpoints, so each can be enforced where the work happens:

| Capacity | Enforced on | Trial (7 days) | Plus | Pro |
|---|---|---|---|---|
| Discovery scans | `POST /api/discovery/run` | 1 / day | 5 / day | 15 / day |
| Company site scans | `POST /api/discovery/opportunities/scan-company` | 3 total | 15 / month | 50 / month |
| Dream companies watched | `POST /api/dream-companies` | 1 | 10 | 30 |
| Active share links | `POST /api/discovery/opportunities/{id}/share` | 3 | 25 | 100 |
| Employer form inspections | `POST /api/browser/inspect` | 3 / day | 25 / month | 100 / month |
| AI cover-letter drafts | `POST /api/applications/{id}/cover-letter/draft` | 5 total | 30 / month | 100 / month |
| AI screening answers | `.../screening-answers/{id}/generate`, `/api/work-items/{id}/generate-answer` | 5 total | 30 / month | 100 / month |
| AI application plans | `POST /api/applications/{id}/plan` | 3 total | 15 / month | 50 / month |
| AI assessments | `POST /api/assessments` | 5 total | 30 / month | 100 / month |
| AI email drafts | `POST /api/applications/{id}/email-draft` | 3 total | 10 / month | 50 / month |
| Professional Record entries | `POST /api/workspace/profile-records` | 5 | 50 | No limit |
| CV variants stored | `POST /api/workspace/evidence-assets` (category cv) | 3 | 10 | 20 |
| Evidence files stored | `POST /api/workspace/evidence-assets` | 10 | 50 | 250 |
| Emails sent through Gmail | `POST /api/integrations/gmail/send`, `/api/correspondence/{id}/send` | 3 total | 50 / month | 250 / month |

Note: trial form inspections at 3 per day allow about 21 in a week, close to a full Plus month (25). Consider "3 total" for the trial.

Principles: trial users get the **same discovery and AI quality**, only a smaller allowance. A failed operation caused by Vardinal must not consume allowance. Quotas reset predictably in the user's billing timezone. Power users beyond Pro go to "contact us for custom capacity" (a real conversation, not a third tier), and credit packs can follow once real usage data exists.

## Regional launch prices (major units; fixed, never live FX)
| Region | Currency | Provider | Plus m / 3m / yr | Pro m / 3m / yr |
|---|---|---|---|---|
| United States and rest of world | USD | Paddle | 29 / 75 / 290 | 49 / 125 / 490 |
| United Kingdom | GBP | Paddle | 23 / 59 / 230 | 39 / 99 / 390 |
| Europe (euro) | EUR | Paddle | 27 / 69 / 270 | 45 / 115 / 450 |
| Brazil | BRL | Paddle | 99 / 249 / 990 | 169 / 429 / 1,690 |
| South Africa | ZAR | Paddle | 349 / 890 / 3,490 | 599 / 1,520 / 5,990 |
| Nigeria | NGN | Paystack | 7,500 / 19,000 / 75,000 | 12,500 / 31,500 / 125,000 |
| India | INR | Paddle | 799 / 1,990 / 7,990 | 1,299 / 3,290 / 12,990 |

Annual = 10 x monthly. Pro is about 1.7 x Plus everywhere. Plus matches your table (the Nigeria Plus price is N7,500). Pro and the 3-month prices are my proposals. Confirm that Paddle accepts your selected currencies for each price override.

## Subscription lifecycle (states the UI understands)
`none` (no trial yet) -> `trialing` -> `active` -> `past_due` (grace period) -> `cancelled` (access until period end, `cancel_at_period_end`) -> `expired`. UI treats `none`, `expired` and `cancelled`-after-end as **Basic**: all data visible and exportable, Profile editing allowed, but scans, AI, email sending and new dream companies return 402.

Trial starts automatically at first `/api/bootstrap` (no card). `POST /api/billing/trial` exists only for accounts that somehow have status `none`.

## Backend responsibilities
1. **Resolve price on the server**: `plan_id + billing_interval + billing_country/region + pricing_version`. Never trust a frontend amount.
2. **Provider routing**: `NG -> paystack`, everything else `paddle`, user may override region (`billing_region`) and the response carries `provider`. Billing country (not IP) governs an existing subscription, so travel does not change price.
3. **Checkout**: create a Paddle transaction or a Paystack `transaction/initialize` with `plan_code`, return `checkout_url`. Success and cancel URLs: `/settings?checkout=success#billing` and `/settings?checkout=cancelled#billing`.
4. **Webhooks are the source of truth** (Paddle subscription and transaction events; Paystack `charge.success`, `subscription.create`, `subscription.disable`, `invoice.payment_failed`). Verify signatures. Be idempotent. The frontend polls `GET /api/billing/subscription` for about 24 seconds after a successful checkout.
5. **Quota enforcement** on every limited operation with the 402 error below. Count only successful operations.
6. **Referrals**: store `referral_code` from `/api/bootstrap`; when the new user verifies their email, credit both accounts +7 days once.
7. **Cancel keeps access to period end** and never deletes data.

### Quota error contract
HTTP `402` (preferred) with the structured body below. A plain `403` whose message says "You have reached your limit ... Upgrade to Pro for more" is also handled: the frontend shows that message in the upgrade prompt. Use `429` only for pure rate limits.
```json
{"detail": {"code": "quota_exceeded", "resource": "scans", "limit": 5, "used": 5, "resets_at": "2026-11-22T00:00:00Z", "plan_id": "plus"}}
```
`code` is one of `quota_exceeded`, `entitlement_required`, `subscription_required`, `plan_required`. `resource` is one of: `scans, site_scans, dream_companies, share_links, browser_inspections, ai_application_prep, ai_screening, ai_planning, ai_assessments, ai_email_drafts, profile_records, cv_variants, evidence_files, emails_sent`. The frontend turns any of these into the upgrade prompt automatically.

## Access codes
Settings > Plan & billing has "Have an access code?" (and the pricing page links to it). `POST /api/billing/redeem {code}` returns the updated subscription (`plan_id`, `status:'active'`, `source:'access_code'`, `current_period_end`). Codes carry a plan, a duration, validity dates and redemption limits, enforced on the server. Return clear `detail` messages for invalid, expired, already-used and wrong-account cases; the frontend shows them under the field. Access-code subscriptions hide payment and cancel controls because there is nothing to bill. Decide server-side what happens when a paying subscriber redeems a code (extend, queue, or reject).

## Where pricing shows up in the UI
- `/pricing` (public): region and interval selectors, plan cards, comparison table, FAQ, schema.org offers.
- Landing: pricing band with a localised "From" price (display-only region guess from the browser time zone).
- Header and footer: Pricing link.
- Account menu: Subscription (with plan badge). Top bar: trial chip. Banner when the plan has ended or payment failed.
- Settings > Plan & billing: status, usage meters, payment portal, cancel and resume, invite link.
- Explore: Scan opportunities with "x of y scans left today" and next-scan countdown.
- Dream companies: plan limit note and pre-check before adding.
- Any limited action: automatic upgrade modal on 402.

## Later, not built
Student and early-career pricing, usage credit packs, institutional licences, price-increase notices, refunds policy page (needs your policy first).

## Metrics to track from day one
Signup to first scan, first AI draft, first application started, trial to paid by region and provider, plan mix, quota-hit rate per resource (tells you where limits are wrong), referral conversion, involuntary churn (failed payments).
