#!/usr/bin/env python3
"""Generates Vardinal's public site: landing, docs-style guides, FAQ, legal and contact pages,
plus robots.txt, sitemap.xml and llms.txt. Run from the frontend folder:

    python tools/build_public_pages.py

Change SITE below (or set VARDINAL_SITE_URL) to your production origin, then re-run.
"""
import json, os, re, html
from datetime import date
from pathlib import Path
import site_content as C

ROOT = Path(__file__).resolve().parent.parent
SITE = os.environ.get("VARDINAL_SITE_URL", "https://vardinal.com").rstrip("/")
BRAND, TAGLINE = "Vardinal", "Make every application defensible."
DESC = "Vardinal is a private career intelligence workspace that helps job seekers discover opportunities, understand what each role needs, and submit accurate, reviewed applications."
TODAY = date.today().isoformat()
OG = SITE + "/static/assets/brand/og/vardinal-og.png"
esc = html.escape

NAV = [("How it works", "/how-it-works"), ("Opportunities", "/opportunities"), ("Pricing", "/pricing"), ("Guides", "/learn"), ("FAQ", "/faq")]
GROUPS = [
    ("Get started", [("/how-it-works", "How it works"), ("/opportunities", "Opportunity intelligence"), ("/pricing", "Pricing")]),
    ("Guides", [("/learn/application-studio", "Application Studio"), ("/learn/evidence-and-profile", "Evidence & Professional Record"),
                ("/learn/dream-companies", "Dream companies"), ("/learn/share-opportunities", "Sharing opportunities"),
                ("/learn/correspondence", "Correspondence & Gmail")]),
    ("Reference", [("/faq", "FAQ"), ("/trust", "Trust & data")]),
    ("Company & legal", [("/contact", "Contact"), ("/privacy", "Privacy policy"), ("/terms", "Terms of service"), ("/cookies", "Cookies & storage")]),
]
FOOT = [
    ("Product", [("/how-it-works", "How it works"), ("/opportunities", "Opportunities"), ("/pricing", "Pricing"), ("/learn/application-studio", "Application Studio"),
                 ("/learn/dream-companies", "Dream companies"), ("/learn/evidence-and-profile", "Evidence & profile")]),
    ("Resources", [("/learn", "Guides"), ("/faq", "FAQ"), ("/learn/share-opportunities", "Share an opportunity"), ("/trust", "Trust & data")]),
    ("Company", [("/contact", "Contact"), ("/trust", "How we protect your data")]),
    ("Legal", [("/privacy", "Privacy policy"), ("/terms", "Terms of service"), ("/cookies", "Cookies & storage")]),
    ("Account", [("/auth?mode=signup", "Create account"), ("/auth?mode=login", "Sign in"), ("/forgot-password", "Reset password")]),
]

def abs_url(path): return SITE + (path if path != "/" else "/")

# ---------------- JSON-LD ----------------
def org():
    return {"@type": "Organization", "@id": SITE + "/#org", "name": BRAND, "url": SITE + "/", "slogan": TAGLINE,
            "logo": SITE + "/static/assets/brand/favicon/favicon-512.png", "description": DESC,
            "contactPoint": {"@type": "ContactPoint", "contactType": "customer support", "email": C.EMAILS["support"], "availableLanguage": "English"}}
def website():
    return {"@type": "WebSite", "@id": SITE + "/#website", "url": SITE + "/", "name": BRAND, "description": DESC, "inLanguage": "en", "publisher": {"@id": SITE + "/#org"}}
def software():
    return {"@type": "SoftwareApplication", "@id": SITE + "/#app", "name": BRAND, "url": SITE + "/", "applicationCategory": "BusinessApplication",
            "operatingSystem": "Web", "description": DESC, "publisher": {"@id": SITE + "/#org"},
            "featureList": C.FEATURES}
def breadcrumb(page):
    items = [("Home", "/")]
    if page["path"].startswith("/learn/"): items.append(("Guides", "/learn"))
    if page["path"] != "/": items.append((page["short"], page["path"]))
    return {"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": abs_url(u)} for i, (n, u) in enumerate(items)]}
def faq_ld(faqs):
    return {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": re.sub(r"<[^>]+>", "", a)}} for q, a in faqs]}
def howto(page):
    return {"@type": "HowTo", "name": page["h1"], "description": page["desc"],
            "step": [{"@type": "HowToStep", "position": i + 1, "name": n, "text": re.sub(r"<[^>]+>", "", t), "url": abs_url(page["path"]) + "#" + sid}
                     for i, (sid, n, t) in enumerate(page.get("howto", []))]}
def graph(page):
    g = [org(), website()]
    kind = page.get("type", "TechArticle")
    wp = {"@type": kind if kind != "Landing" else "WebPage", "@id": abs_url(page["path"]) + "#page", "url": abs_url(page["path"]), "name": page["title"],
          "description": page["desc"], "inLanguage": "en", "isPartOf": {"@id": SITE + "/#website"}, "about": {"@id": SITE + "/#org"},
          "dateModified": TODAY, "primaryImageOfPage": {"@type": "ImageObject", "url": OG}}
    if kind in ("TechArticle", "Article"):
        wp.update({"headline": page["h1"], "author": {"@id": SITE + "/#org"}, "publisher": {"@id": SITE + "/#org"}, "datePublished": page.get("published", TODAY)})
    g.append(wp)
    if page["path"] != "/": g.append(breadcrumb(page))
    if page["path"] == "/": g.append(software())
    if page.get("offers"):
        sw = software(); sw["offers"] = page["offers"]; g.append(sw)
    if page.get("faqs"): g.append(faq_ld(page["faqs"]))
    if page.get("howto"): g.append(howto(page))
    return {"@context": "https://schema.org", "@graph": g}

# ---------------- Head, header, footer ----------------
def head(page, css):
    url = abs_url(page["path"])
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<meta name="theme-color" content="#08080A"><meta name="color-scheme" content="dark">'
        '<title>%s</title><meta name="description" content="%s">'
        '<link rel="canonical" href="%s"><meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1,max-video-preview:-1">'
        '<meta name="author" content="%s"><meta name="application-name" content="%s">'
        '<meta property="og:type" content="%s"><meta property="og:site_name" content="%s"><meta property="og:title" content="%s">'
        '<meta property="og:description" content="%s"><meta property="og:url" content="%s"><meta property="og:image" content="%s">'
        '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="Vardinal: make every application defensible">'
        '<meta property="og:locale" content="en">'
        '<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="%s"><meta name="twitter:description" content="%s"><meta name="twitter:image" content="%s">'
        '<link rel="alternate" type="text/plain" href="%s/llms.txt" title="LLM-readable summary">'
        '<link rel="icon" href="/static/assets/brand/favicon/favicon.ico" sizes="any"><link rel="icon" type="image/svg+xml" href="/static/assets/brand/svg/vardinal-emblem-white.svg">'
        '<link rel="apple-touch-icon" href="/static/assets/brand/favicon/favicon-180.png"><link rel="manifest" href="/static/seo/site.webmanifest">'
        '<link rel="preload" href="/static/fonts/inter-var.woff2" as="font" type="font/woff2" crossorigin>'
        '<link rel="preload" href="/static/fonts/instrument-serif.woff2" as="font" type="font/woff2" crossorigin>'
        '<link rel="stylesheet" href="/static/css/vardinal/system.css"><link rel="stylesheet" href="/static/css/pages/site.css">%s'
        '<script type="application/ld+json">%s</script></head>') % (
        esc(page["title"]), esc(page["desc"]), url, BRAND, BRAND,
        "website" if page["path"] == "/" else "article", BRAND, esc(page["title"]), esc(page["desc"]), url, OG,
        esc(page["title"]), esc(page["desc"]), OG, SITE, css, json.dumps(graph(page), ensure_ascii=False, separators=(",", ":")))

def header(current=""):
    links = "".join('<a href="%s"%s>%s</a>' % (u, ' aria-current="page"' if u == current else "", n) for n, u in NAV)
    return ('<a class="skip" href="#main">Skip to content</a><header class="pub-head"><a class="pub-brand" href="/" aria-label="Vardinal home">'
        '<img src="/static/assets/brand/svg/vardinal-emblem-white.svg" alt="" width="28" height="28"><b>VARDINAL</b></a>'
        '<nav class="pub-nav" aria-label="Primary">%s</nav><div class="pub-cta"><a class="btn quiet sm" href="/auth?mode=login">Sign in</a>'
        '<a class="btn primary sm" href="/auth?mode=signup">Get started</a>'
        '<details class="m-menu"><summary aria-label="Open menu"><svg class="i" viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"/></svg></summary>'
        '<div class="m-panel">%s<a href="/auth?mode=login">Sign in</a><a class="btn primary" href="/auth?mode=signup">Get started</a></div></details></div></header>') % (links, links)

def footer():
    cols = "".join('<nav class="fcol" aria-label="%s"><h2>%s</h2>%s</nav>' % (t, t, "".join('<a href="%s">%s</a>' % (u, n) for u, n in ls)) for t, ls in FOOT)
    return ('<footer class="site-foot"><div class="wrap"><div class="foot-grid"><div class="foot-brand">'
        '<a class="pub-brand" href="/"><img src="/static/assets/brand/svg/vardinal-emblem-white.svg" alt="" width="34" height="34"><b>VARDINAL</b></a>'
        '<p class="foot-tag">%s</p><p class="foot-desc">A private workspace for finding roles you fit, preparing evidence-grounded applications and keeping a trustworthy record of what you submit.</p>'
        '<a class="btn primary" href="/auth?mode=signup">Create your workspace</a></div>%s</div>'
        '<div class="foot-base"><span>© %s Vardinal. All rights reserved.</span><span class="foot-mini"><a href="/privacy">Privacy</a><a href="/terms">Terms</a><a href="/cookies">Cookies</a><a href="/contact">Contact</a></span></div></div></footer>'
        '<script>try{var r=new URLSearchParams(location.search).get("ref");if(r)localStorage.setItem("vardinalRef",r.slice(0,40))}catch(e){}document.addEventListener("DOMContentLoaded",function(){var s=document.querySelector(".sticky-cta");if(!s)return;var f=function(){s.classList.toggle("show",window.scrollY>520)};addEventListener("scroll",f,{passive:true});f()})</script>') % (TAGLINE, cols, date.today().year)

def sticky_cta():
    return '<div class="sticky-cta" role="complementary"><a class="btn primary lg" href="/auth?mode=signup">Start finding roles</a></div>'

# ---------------- Docs layout ----------------
def slug(s): return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
def build_toc(body):
    heads = re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', body)
    return "".join('<a href="#%s">%s</a>' % (i, re.sub(r"<[^>]+>", "", t)) for i, t in heads)

def docs_page(page):
    side = "".join('<div class="dn-group"><h2>%s</h2>%s</div>' % (g, "".join('<a href="%s"%s>%s</a>' % (u, ' aria-current="page"' if u == page["path"] else "", n) for u, n in ls)) for g, ls in GROUPS)
    body = page["body"]
    faqs = page.get("faqs")
    if faqs:
        body += '<h2 id="faq">Frequently asked questions</h2><div class="faq-list">%s</div>' % "".join('<details><summary>%s</summary><div class="ans">%s</div></details>' % (esc(q), a) for q, a in faqs)
    toc = build_toc(body)
    crumbs = '<nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a>%s<span>%s</span></nav>' % ('<a href="/learn">Guides</a>' if page["path"].startswith("/learn/") else "", esc(page["short"]))
    notice = ""
    if page.get("legal") and C.LEGAL_DRAFT:
        notice = '<div class="notice warn legal-note"><svg class="i" viewBox="0 0 24 24"><path d="M12 4 3 20h18z"/><path d="M12 10v4M12 17h.01"/></svg><span><b>Draft for legal review.</b> Bracketed items such as [Legal entity name] must be completed and this page reviewed by counsel before launch.</span></div>'
    nxt = ""
    if page.get("next"):
        nxt = '<a class="next-card" href="%s"><small>Next</small><b>%s</b></a>' % page["next"]
    cta = '' if page.get("legal") else '<aside class="doc-cta"><h2>Ready to try it?</h2><p>Create your workspace in about a minute. You stay in control of every submission.</p><a class="btn primary lg" href="/auth?mode=signup">Start finding roles</a></aside>'
    return (head(page, "") + '<body>' + header() +
        '<div class="docs wrap"><details class="dn-mobile"><summary>Browse guides</summary>%s</details><aside class="dn" aria-label="Guides">%s</aside>'
        '<main id="main" class="doc-main"><article>%s<h1>%s</h1><p class="answer">%s</p>%s%s%s%s</article></main>'
        '<aside class="toc" aria-label="On this page"><h2>On this page</h2>%s</aside></div>%s%s</body></html>') % (
        side, side, crumbs, esc(page["h1"]), page["answer"], notice, body, nxt, cta, toc, footer(), sticky_cta() if not page.get("legal") else "")

def write(rel, content):
    p = ROOT / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(content, encoding="utf-8")

def learn_index():
    page = C.LEARN_INDEX
    cards = "".join('<a class="g-card" href="%s"><b>%s</b><p>%s</p></a>' % (u, esc(t), esc(d)) for u, t, d in C.GUIDE_CARDS)
    page = dict(page, body='<div class="g-grid">%s</div>' % cards)
    return docs_page(page)

def main():
    urls = []
    for pg in C.PAGES:
        write("templates/" + pg["file"], docs_page(pg)); urls.append((pg["path"], pg.get("priority", "0.7")))
    write("templates/learn.html", learn_index()); urls.append(("/learn", "0.8"))
    write("templates/landing.html", C.landing(head, header, footer, sticky_cta, SITE, TAGLINE)); urls.insert(0, ("/", "1.0"))
    write("templates/pricing.html", C.pricing(head, header, footer, sticky_cta, SITE)); urls.insert(1, ("/pricing", "0.9"))
    # SEO files
    sm = ['<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u, pr in urls:
        sm.append("<url><loc>%s</loc><lastmod>%s</lastmod><changefreq>%s</changefreq><priority>%s</priority></url>" % (abs_url(u), TODAY, "weekly" if pr >= "0.8" else "monthly", pr))
    sm.append("</urlset>")
    write("static/seo/sitemap.xml", "\n".join(sm))
    agents = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "PerplexityBot", "Google-Extended", "Applebot-Extended", "CCBot"]
    private = ["/briefing", "/explore", "/opportunity", "/applications", "/application-studio", "/correspondence", "/profile", "/settings", "/onboarding", "/auth", "/verify-email", "/forgot-password", "/share/", "/api/"]
    dis = "\n".join("Disallow: " + p for p in private)
    rb = "# Vardinal robots.txt\nUser-agent: *\nAllow: /\n%s\n\n" % dis
    for a in agents: rb += "User-agent: %s\nAllow: /\n%s\n\n" % (a, dis)
    rb += "Sitemap: %s/sitemap.xml\n" % SITE
    write("static/seo/robots.txt", rb)
    write("static/seo/llms.txt", C.llms_txt(SITE, urls))
    print("Built %d pages for %s" % (len(urls), SITE))

if __name__ == "__main__":
    main()
