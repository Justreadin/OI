# Frontend API usage (generated)

Run `python tools/extract_api_usage.py` to regenerate. Compared against `docs/openapi_paths.txt`.

Dynamic calls built in loops (for example the integrity-check URLs in `opportunity.js`) are listed in `FRONTEND_API_CONTRACT.md` instead.

## Not in your registered routes (13): add these or change the frontend

| Method | Path | Used in |
|---|---|---|
| `GET` | `/api/applications/{}/audit-trail` | `studio.js` |
| `POST` | `/api/billing/cancel` | `billing.js`, `settings.js` |
| `POST` | `/api/billing/checkout` | `billing.js` |
| `GET` | `/api/billing/plans` | `billing.js` |
| `POST` | `/api/billing/portal` | `billing.js` |
| `POST` | `/api/billing/redeem` | `settings.js` |
| `POST` | `/api/billing/resume` | `billing.js`, `settings.js` |
| `GET` | `/api/billing/subscription` | `billing.js` |
| `POST` | `/api/billing/trial` | `billing.js` |
| `POST` | `/api/discovery/employers/discover` | `companies.js` |
| `GET` | `/api/discovery/run/{}` | `explore.js` |
| `POST` | `/api/notifications/unsubscribe` | `unsubscribe.html` |
| `GET` | `/api/referrals/me` | `settings.js` |

## Registered routes the frontend calls (68)

| Method | Path | Used in |
|---|---|---|
| `GET` | `/api/account/deletion-request` | `settings.js` |
| `POST` | `/api/account/deletion-request` | `settings.js` |
| `POST` | `/api/application-intelligence/plan` | `shell.js` |
| `POST` | `/api/applications` | `opportunity.js` |
| `POST` | `/api/applications/{}/approve` | `studio.js` |
| `POST` | `/api/applications/{}/cover-letter/draft` | `studio.js` |
| `PUT` | `/api/applications/{}/cover-letter/draft` | `studio.js` |
| `PUT` | `/api/applications/{}/execution-preference` | `studio.js` |
| `PUT` | `/api/applications/{}/materials` | `studio.js` |
| `GET` | `/api/applications/{}/materials/cv-variants` | `studio.js` |
| `POST` | `/api/applications/{}/plan` | `studio.js` |
| `POST` | `/api/applications/{}/requirements/progress` | `studio.js` |
| `PUT` | `/api/applications/{}/screening-answers/{}` | `studio.js` |
| `POST` | `/api/applications/{}/screening-answers/{}/generate` | `studio.js` |
| `POST` | `/api/applications/{}/screening-questions` | `studio.js` |
| `GET` | `/api/applications/{}/studio` | `studio.js` |
| `POST` | `/api/applications/{}/studio/reconfigure` | `studio.js` |
| `POST` | `/api/applications/{}/studio/transition` | `studio.js` |
| `GET` | `/api/applications/{}/submission-history` | `studio.js` |
| `POST` | `/api/applications/{}/submission-reports` | `studio.js` |
| `GET` | `/api/applications/{}/work-items` | `studio.js` |
| `GET` | `/api/briefings` | `briefing.js` |
| `POST` | `/api/browser/fill` | `studio.js` |
| `POST` | `/api/browser/inspect` | `shell.js`, `studio.js` |
| `GET` | `/api/candidate/applications` | `applications.js`, `correspondence.js` |
| `GET` | `/api/candidate/applications/{}/revisions` | `studio.js` |
| `GET` | `/api/correspondence` | `correspondence.js`, `studio.js` |
| `POST` | `/api/correspondence` | `correspondence.js`, `shell.js` |
| `PATCH` | `/api/correspondence/{}` | `correspondence.js` |
| `POST` | `/api/correspondence/{}/send` | `correspondence.js` |
| `GET` | `/api/discovery/companies` | `companies.js` |
| `GET` | `/api/discovery/companies/coverage/summary` | `settings.js` |
| `GET` | `/api/discovery/companies/{}` | `companies.js` |
| `GET` | `/api/discovery/coverage` | `settings.js` |
| `GET` | `/api/discovery/opportunities` | `explore.js` |
| `POST` | `/api/discovery/opportunities/scan-company` | `companies.js` |
| `GET` | `/api/discovery/opportunities/{}` | `opportunity.js` |
| `POST` | `/api/discovery/opportunities/{}/share` | `shareLinks.js` |
| `GET` | `/api/discovery/opportunities/{}/share/{}` | `share.html` |
| `POST` | `/api/discovery/run` | `explore.js` |
| `GET` | `/api/discovery/share-links` | `shareLinks.js` |
| `DELETE` | `/api/discovery/share-links/{}` | `shareLinks.js` |
| `POST` | `/api/discovery/share/{}/apply` | `share.html` |
| `GET` | `/api/discovery/source-catalog` | `settings.js` |
| `GET` | `/api/dream-companies` | `briefing.js` |
| `POST` | `/api/dream-companies` | `companies.js` |
| `DELETE` | `/api/dream-companies/{}` | `dream.js` |
| `PATCH` | `/api/dream-companies/{}` | `dream.js` |
| `GET` | `/api/dream-companies/{}/history` | `dream.js` |
| `GET` | `/api/dream-companies/{}/matches` | `dream.js` |
| `DELETE` | `/api/integrations/gmail` | `settings.js` |
| `GET` | `/api/integrations/gmail` | `correspondence.js`, `settings.js` |
| `POST` | `/api/integrations/gmail/connect` | `settings.js` |
| `PATCH` | `/api/onboarding` | `onboarding.html` |
| `POST` | `/api/opportunities/{}/save` | `explore.js`, `opportunity.js` |
| `GET` | `/api/preferences` | `settings.js` |
| `PATCH` | `/api/preferences` | `settings.js`, `onboarding.html` |
| `GET` | `/api/v16/client-config` | `api.js`, `auth.html`, `forgot-password.html`, `verify-email.html` |
| `GET` | `/api/work-items` | `applications.js` |
| `POST` | `/api/work-items` | `shell.js` |
| `POST` | `/api/work-items/{}/associate` | `applications.js` |
| `POST` | `/api/work-items/{}/generate-answer` | `applications.js` |
| `GET` | `/api/workspace/evidence-assets` | `profile.js`, `studio.js` |
| `POST` | `/api/workspace/evidence-assets` | `profile.js`, `studio.js`, `onboarding.html` |
| `GET` | `/api/workspace/evidence-assets/{}/versions` | `profile.js`, `studio.js` |
| `GET` | `/api/workspace/profile-records` | `profile.js` |
| `POST` | `/api/workspace/profile-records` | `profile.js` |
| `POST` | `/api/workspace/profile-records/{}/publish` | `profile.js` |
