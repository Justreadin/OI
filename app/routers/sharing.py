
"""Public opportunity share viewer. Renders a standalone HTML page."""
from __future__ import annotations

import hashlib
import html
import json
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app.routers.auth import get_db
from app.services.persistence.firestore_shared import SharedOpportunityStore


router = APIRouter(tags=["share"])


@router.get("/s/{token}", response_class=HTMLResponse, include_in_schema=False)
def public_opportunity_share(
    token: str,
    request: Request,
    db=Depends(get_db),
):
    digest = hashlib.sha256(token.encode()).hexdigest()
    ref = db.collection("opportunity_share_links").document(digest)
    snap = ref.get()
    data = snap.to_dict() or {}

    if (
        not snap.exists
        or data.get("revoked_at")
        or not data.get("expires_at")
        or data["expires_at"] <= datetime.now(timezone.utc)
    ):
        return HTMLResponse(
            '<!doctype html><title>Link unavailable · Vardinal</title>'
            "<main><h1>This opportunity link is unavailable.</h1>"
            '<p>It may have expired or been revoked.</p>'
            '<a href="/">Explore Vardinal</a></main>',
            status_code=404,
        )

    row = SharedOpportunityStore(db).get_opportunity(
        data.get("opportunity_id", "")
    )
    if not row or not row.get("active", True):
        return HTMLResponse(
            '<!doctype html><title>Opportunity unavailable · Vardinal</title>'
            "<main><h1>This opportunity is no longer available.</h1>"
            '<a href="/">Explore Vardinal</a></main>',
            status_code=404,
        )

    title = html.escape(str(row.get("title") or "Opportunity")[:300])
    company = html.escape(
        str(row.get("company") or "Employer not identified")[:200]
    )
    location = html.escape(
        str(row.get("location") or "Location not specified")[:200]
    )
    description = html.escape(
        str(row.get("description") or "No description supplied.")[:5000]
    )
    work_mode = html.escape(
        str(row.get("work_mode") or row.get("work_arrangement") or "")[:80]
    )
    opportunity_type = html.escape(
        str(row.get("opportunity_type") or row.get("type") or "")[:80]
    )
    deadline = html.escape(
        str(row.get("deadline") or row.get("application_deadline") or "")[:120]
    )

    compensation = row.get("compensation") or {}
    compensation_label = (
        html.escape(
            str(
                compensation.get("display")
                or compensation.get("range")
                or compensation.get("amount")
                or ""
            )[:160]
        )
        if isinstance(compensation, dict)
        else html.escape(str(compensation)[:160])
    )

    detail_items = "".join(
        f"<span>{label}: {value}</span>"
        for label, value in [
            ("WORK ARRANGEMENT", work_mode),
            ("OPPORTUNITY TYPE", opportunity_type),
            ("COMPENSATION", compensation_label),
            ("DEADLINE", deadline),
        ]
        if value
    )

    source = str(row.get("url") or "")
    if urlparse(source).scheme not in {"https", "http"}:
        source = ""

    stamp = datetime.now(timezone.utc)
    try:
        ref.update(
            {
                "access_count": int(data.get("access_count", 0)) + 1,
                "last_accessed_at": stamp,
            }
        )
    except Exception:
        pass

    share_title = json.dumps(str(row.get("title") or "Opportunity"))

    page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer"><meta property="og:type" content="website"><meta property="og:site_name" content="Vardinal"><meta property="og:title" content="{title} · {company}"><meta property="og:description" content="{location} · Shared through Vardinal"><title>{title} · Vardinal</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#000;color:#fff;font:16px/1.65 Arial,sans-serif}}main{{max-width:820px;margin:7vh auto;padding:32px}}.brand{{letter-spacing:.2em;font-size:12px;color:#aaa}}h1{{font-size:clamp(32px,6vw,56px);line-height:1.05;margin:42px 0 12px}}.muted{{color:#aaa}}.meta{{display:flex;gap:10px;flex-wrap:wrap;color:#aaa;font-size:13px}}.panel{{border:1px solid #292929;background:#0a0a0a;padding:26px;margin:28px 0;white-space:pre-wrap}}a,button{{color:#fff}}.actions{{display:flex;gap:12px;flex-wrap:wrap;margin:28px 0}}.button{{display:inline-flex;align-items:center;justify-content:center;min-height:50px;border:1px solid #fff;padding:12px 22px;text-decoration:none;font:600 12px Arial,sans-serif;letter-spacing:.08em;background:#fff;color:#000}}.secondary{{background:transparent;color:#fff}}button{{cursor:pointer}}footer{{border-top:1px solid #292929;padding-top:20px;color:#888;font-size:12px}}@media(max-width:600px){{main{{padding:24px 20px;margin:3vh auto}}.actions{{display:grid}}.button{{width:100%}}}}</style></head><body><main><div class="brand">VARDINAL / OPPORTUNITY INTELLIGENCE</div><h1>{title}</h1><p class="meta"><span>{company}</span><span>·</span><span>{location}</span></p><p class="meta">{detail_items}</p><section class="panel">{description}</section><p class="muted">This opportunity was shared through Vardinal. Details may change; Vardinal will check availability again when you start an application.</p><div class="actions"><a class="button" href="/apply/continue#{token}">APPLY WITH VARDINAL</a><button class="button secondary" id="share-opportunity" type="button">↗ SHARE</button></div><footer><a href="/">Discover opportunities with Vardinal ↗</a></footer></main><script>document.getElementById('share-opportunity').addEventListener('click',async()=>{{const url=location.href;try{{if(navigator.share)await navigator.share({{title:{share_title},text:'Opportunity shared through Vardinal',url}});else if(navigator.clipboard?.writeText){{await navigator.clipboard.writeText(url);document.getElementById('share-opportunity').textContent='LINK COPIED'}}else{{window.prompt('Copy this Vardinal opportunity link',url)}}}}catch(e){{if(e.name!=='AbortError'){{window.prompt('Copy this Vardinal opportunity link',url)}}}}}});</script></body></html>'''

    return HTMLResponse(
        page,
        headers={
            "Cache-Control": "no-store",
            "X-Robots-Tag": "noindex, nofollow",
            "Referrer-Policy": "no-referrer",
        },
    )
