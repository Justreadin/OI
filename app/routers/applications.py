
# app/routers/applications.py
"""Application continuity page.

Redirects an authenticated candidate to the studio after validating
and resuming an application from a shared opportunity.
"""
from __future__ import annotations

import json

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.core.production import firebase_web_config


router = APIRouter(tags=["applications"])


@router.get(
    "/apply/continue",
    response_class=HTMLResponse,
    include_in_schema=False,
)
def apply_continuation_page() -> HTMLResponse:
    """Serve the application continuity page."""
    config = firebase_web_config()

    page = f"""<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="robots" content="noindex,nofollow">
    <meta name="referrer" content="no-referrer">
    <title>Continue application · Vardinal</title>

    <link
        rel="stylesheet"
        href="/static/monochrome.css?v=22.8.0"
    >

    <style>
        body {{
            margin: 0;
            background: #000;
            color: #fff;
            font: 15px/1.6 Arial, sans-serif;
        }}

        main {{
            max-width: 620px;
            margin: 15vh auto;
            padding: 28px;
        }}

        .eyebrow {{
            font-size: 11px;
            letter-spacing: .2em;
            color: #aaa;
        }}

        h1 {{
            font-size: clamp(34px, 7vw, 54px);
            line-height: 1.05;
        }}

        p {{
            color: #aaa;
        }}

        a {{
            color: #fff;
        }}
    </style>
</head>

<body>
    <main>
        <div class="eyebrow">VARDINAL / APPLICATION CONTINUITY</div>

        <h1>Taking you to your application.</h1>

        <p id="status" role="status">
            Checking your secure workspace…
        </p>

        <p>
            <a href="/">Return to Vardinal</a>
        </p>
    </main>

    <script type="module">
        import {{ initializeApp }} from
            'https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js';

        import {{ getAuth, onAuthStateChanged }} from
            'https://www.gstatic.com/firebasejs/10.14.1/firebase-auth.js';

        const config = {json.dumps(config)};
        const status = document.getElementById('status');

        let state = new URLSearchParams(location.search).get('state') || '';
        let token = location.hash.slice(1);

        const validToken = /^[A-Za-z0-9_-]{{32,160}}$/;
        const validState = /^[A-Za-z0-9-]{{36}}$/;

        // Preserve the shared-opportunity token without leaving it in the URL.
        if (token && validToken.test(token)) {{
            state = crypto.randomUUID();

            localStorage.setItem(
                'vardinal_pending_share_' + state,
                token
            );

            history.replaceState(
                null,
                '',
                location.pathname + '?state=' + encodeURIComponent(state)
            );
        }} else if (state) {{
            token = localStorage.getItem(
                'vardinal_pending_share_' + state
            ) || '';
        }}

        if (!validToken.test(token) || !validState.test(state)) {{
            status.textContent =
                'This opportunity link is invalid or unavailable in this browser. ' +
                'Open the original Vardinal link again.';
        }} else {{
            const auth = getAuth(initializeApp(config));

            onAuthStateChanged(auth, async (user) => {{
                if (!user || !user.emailVerified) {{
                    location.replace(
                        '/auth?mode=signup&next=' +
                        encodeURIComponent('/apply/continue?state=' + state)
                    );
                    return;
                }}

                try {{
                    const idToken = await user.getIdToken(true);

                    const response = await fetch(
                        '/api/discovery/share/' +
                        encodeURIComponent(token) +
                        '/apply',
                        {{
                            method: 'POST',
                            headers: {{
                                Authorization: 'Bearer ' + idToken,
                            }},
                        }}
                    );

                    const data = await response.json();

                    if (!response.ok) {{
                        throw new Error(
                            data.detail || 'Unable to continue this application.'
                        );
                    }}

                    localStorage.removeItem(
                        'vardinal_pending_share_' + state
                    );

                    status.textContent = data.resumed
                        ? 'Opening your existing application…'
                        : 'Creating your private application workspace…';

                    location.replace(data.studio_url);

                }} catch (error) {{
                    status.textContent =
                        error.message ||
                        'Unable to continue. Please return to the shared opportunity and try again.';
                }}
            }});
        }}
    </script>
</body>
</html>"""

    return HTMLResponse(
        content=page,
        headers={
            "Cache-Control": "no-store",
            "X-Robots-Tag": "noindex, nofollow",
            "Referrer-Policy": "no-referrer",
        },
    )
