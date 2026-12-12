"""Respectful, deduplicated vacancy ingestion from public feeds and employer ATS job boards."""
import asyncio, json, logging, re, urllib.parse, urllib.robotparser, socket, ipaddress, xml.etree.ElementTree as ET, gzip, zlib
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
import httpx
from bs4 import BeautifulSoup
from app.core.config import settings

log=logging.getLogger(__name__)

# A realistic browser UA prevents Cloudflare/CDNs from blocking the request.
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# CRITICAL: Only request gzip and deflate. 
# Do NOT request br or zstd unless you have the optional httpx dependencies installed.
# This prevents the server from sending an encoding we can't handle.
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate", 
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1"
}

TIMEOUT=httpx.Timeout(25.0,connect=10.0)
LIMIT=max(50,min(settings.max_jobs_per_source,500))
_PENDING_URLS=set()
_PENDING_DEDUP={}

class _PublicDNSPinnedBackend:
    """Resolve once, reject non-public answers, then connect to that exact IP.

    TLS still uses the original request hostname because httpcore owns the TLS
    handshake; only the TCP destination is pinned. This closes the preflight /
    connection DNS-rebinding gap for direct HTTPS requests.
    """
    def __init__(self):
        from httpcore._backends.auto import AutoBackend
        self._backend=AutoBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        loop=asyncio.get_running_loop()
        try:
            answers=await loop.getaddrinfo(host,port,type=socket.SOCK_STREAM)
        except Exception as exc:
            raise ValueError("Destination hostname could not be resolved safely.") from exc
        addresses=[]
        for answer in answers:
            address=answer[4][0]
            try: parsed=ipaddress.ip_address(address)
            except ValueError: raise ValueError("DNS returned an invalid destination address.")
            if not parsed.is_global:
                raise ValueError("Private or non-public DNS destination blocked.")
            if address not in addresses: addresses.append(address)
        if not addresses: raise ValueError("Destination hostname returned no public addresses.")
        last_error=None
        for address in addresses:
            try:
                return await self._backend.connect_tcp(address,port,timeout,local_address,socket_options)
            except Exception as exc: last_error=exc
        raise last_error or OSError("Unable to connect to pinned public destination.")

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise ValueError("Unix socket destinations are not permitted for public career-page requests.")

    async def sleep(self, seconds):
        await self._backend.sleep(seconds)

class _PinnedAsyncHTTPTransport(httpx.AsyncHTTPTransport):
    def __init__(self, *, timeout_limits=None):
        import httpcore
        limits=timeout_limits or httpx.Limits(max_connections=4,max_keepalive_connections=2,keepalive_expiry=5)
        super().__init__(trust_env=False,limits=limits)
        ssl_context=self._pool._ssl_context
        self._pool=httpcore.AsyncConnectionPool(ssl_context=ssl_context,max_connections=limits.max_connections,
            max_keepalive_connections=limits.max_keepalive_connections,keepalive_expiry=limits.keepalive_expiry,
            network_backend=_PublicDNSPinnedBackend(),retries=0)

class CollectorExecutionError(RuntimeError):
    """A provider failed after a possibly useful partial observation."""
    def __init__(self, message, *, new_records=0, completed_units=0, failed_units=1):
        super().__init__(message)
        self.new_records=int(new_records or 0)
        self.completed_units=int(completed_units or 0)
        self.failed_units=int(failed_units or 0)

def upsert(db,source,sid,company,title,location,description,url,published=""):
    # Firestore path delegates to a narrow ingestion adapter; it never emulates ORM methods.
    if hasattr(db, "ingest"):
        return db.ingest(source,sid,company,title,location,description,url,published)
    from app.legacy.models import Job, OpportunityVerification, OpportunityDeduplication
    if not title or not url: return 0
    try:
        p=urllib.parse.urlparse(str(url))
        if p.scheme not in ("http","https") or not p.netloc:return 0
    except Exception:return 0
    url=str(url).split("#")[0][:2000]
    if url in _PENDING_URLS:return 0
    old=db.query(Job).filter_by(url=url).first()
    _PENDING_URLS.add(url)
    from app.services.classification.scoring import score_job_detailed, classify_opportunity_type
    from app.services.classification.application_channels import classify_application_channel
    from app.services.application.integrity import opportunity_hash, canonical_url
    from datetime import datetime, timezone
    channel=classify_application_channel(str(description or ""), url)
    prefs={}
    try:
        from app.services.candidate.preferences import get_preferences
        prefs=get_preferences()
    except Exception: pass
    score,track,eligibility,reasons,evidence=score_job_detailed(str(title),str(location or ""),str(description or ""),prefs)
    opportunity_type=classify_opportunity_type(str(title),str(description or ""),str(location or ""))
    qualification="excluded" if eligibility=="ineligible" else "qualified" if score >= int(prefs.get("minimum_fit_score",65)) and eligibility!="verify" else "review"
    now=datetime.now(timezone.utc)
    dedup=opportunity_hash(str(title),str(company or "Unknown"),str(location or "Not specified"))
    reference={"source":str(source)[:80],"url":canonical_url(url),"discovered_at":now.isoformat()}
    if old:
        old.score,old.track,old.eligibility,old.reasons=score,track,eligibility,reasons
        old.opportunity_type=opportunity_type
        old.eligibility_evidence=json.dumps(evidence); old.qualification=qualification
        if description:old.description=str(description)[:40000]
        if published and (not old.published_at or str(published)>old.published_at):old.published_at=str(published)[:100]
        old.application_method=channel["method"]; old.application_method_confidence=channel["confidence"]
        old.application_email=channel["recipient"]; old.application_method_evidence=channel["evidence"]
        old.active=True; old.last_seen_at=now; old.dedup_hash=dedup; old.canonical_url=canonical_url(url)
        refs=[]
        try: refs=json.loads(old.source_references_json or "[]")
        except Exception: pass
        if not any(x.get("url")==reference["url"] and x.get("source")==reference["source"] for x in refs): refs.append(reference)
        old.source_references_json=json.dumps(refs,ensure_ascii=False)
        if not old.primary_source: old.primary_source=source
        canonical_record=db.get(Job,old.canonical_id) if old.canonical_id else old
        from app.legacy.models import OpportunityVerification
        if not db.query(OpportunityVerification).filter_by(opportunity_id=canonical_record.id).first():
            db.add(OpportunityVerification(opportunity_id=canonical_record.id,status=canonical_record.verification_status or "new",notes="Initial source discovery; not independently verified."))
        if canonical_record is not old:
            canonical_refs=[]
            try: canonical_refs=json.loads(canonical_record.source_references_json or "[]")
            except Exception: pass
            if not any(x.get("url")==reference["url"] and x.get("source")==reference["source"] for x in canonical_refs): canonical_refs.append(reference)
            canonical_record.source_references_json=json.dumps(canonical_refs,ensure_ascii=False)
            canonical_record.last_seen_at=now
        return 0
    canonical=db.query(Job).filter_by(dedup_hash=dedup,canonical_id=None).first() or _PENDING_DEDUP.get(dedup)
    if canonical:
        alias=Job(source=str(source)[:80],source_id=str(sid or url)[:300],company=str(company or "Unknown")[:300],
          title=str(title)[:500],location=str(location or "Not specified")[:500],description=str(description or "")[:40000],url=url,
          published_at=str(published or "")[:100],score=score,track=track,opportunity_type=opportunity_type,eligibility=eligibility,
          reasons=reasons,eligibility_evidence=json.dumps(evidence),qualification=qualification,
          application_method=channel["method"],application_method_confidence=channel["confidence"],application_email=channel["recipient"],
          application_method_evidence=channel["evidence"],canonical_id=canonical.id,dedup_hash=dedup,canonical_url=canonical_url(url),verification_status="new",
          source_references_json=json.dumps([reference],ensure_ascii=False),primary_source=str(source)[:100])
        db.add(alias); db.flush()
        from app.legacy.models import OpportunityDeduplication
        db.add(OpportunityDeduplication(canonical_id=canonical.id,source_reference_id=alias.id,dedup_hash=dedup))
        refs=[]
        try: refs=json.loads(canonical.source_references_json or "[]")
        except Exception: pass
        if not any(x.get("url")==reference["url"] and x.get("source")==reference["source"] for x in refs): refs.append(reference)
        canonical.source_references_json=json.dumps(refs,ensure_ascii=False)
        canonical.last_seen_at=now
        if not canonical.discovered_at or (canonical.discovered_at.replace(tzinfo=timezone.utc) if canonical.discovered_at.tzinfo is None else canonical.discovered_at)>now:
            canonical.discovered_at=now
        # Recompute from the canonical record only; never inherit the alias score.
        try:
            canonical_score,canonical_track,canonical_eligibility,canonical_reasons,canonical_evidence=score_job_detailed(canonical.title,canonical.location,canonical.description,prefs)
            canonical.score=canonical_score; canonical.track=canonical_track; canonical.eligibility=canonical_eligibility
            canonical.reasons=canonical_reasons; canonical.eligibility_evidence=json.dumps(canonical_evidence)
        except Exception: pass
        return 0
    canonical_job=Job(source=str(source)[:80],source_id=str(sid or url)[:300],company=str(company or "Unknown")[:300],
      title=str(title)[:500],location=str(location or "Not specified")[:500],description=str(description or "")[:40000],url=url,
      published_at=str(published or "")[:100],score=score,track=track,opportunity_type=opportunity_type,eligibility=eligibility,
      reasons=reasons,eligibility_evidence=json.dumps(evidence),qualification=qualification,application_method=channel["method"],
      application_method_confidence=channel["confidence"],application_email=channel["recipient"],application_method_evidence=channel["evidence"],
      dedup_hash=dedup,canonical_url=canonical_url(url),verification_status="new",source_references_json=json.dumps([reference],ensure_ascii=False),primary_source=str(source)[:100])
    db.add(canonical_job); db.flush(); _PENDING_DEDUP[dedup]=canonical_job
    from app.legacy.models import OpportunityVerification
    db.add(OpportunityVerification(opportunity_id=canonical_job.id,status="new",notes="Newly discovered; not independently verified."))
    return 1

async def _get_json(client,url,params=None):
    r=await client.get(url,params=params);r.raise_for_status()
    return r.json()

async def _client():
    return httpx.AsyncClient(timeout=TIMEOUT,headers=HEADERS,follow_redirects=True,
      limits=httpx.Limits(max_connections=12,max_keepalive_connections=6))

MYJOBMAG_BASE = "https://www.myjobmag.com"
MYJOBMAG_LISTING_PATHS = (
    "/jobs",
    "/internship/",
    "/jobs-by-title/graduate-trainee",
    "/jobs-by-title/internship-positions",
)


def _myjobmag_listing_cards(soup, page_url):
    """Extract job cards conservatively from MyJobMag listing pages.

    The site has changed its markup over time, so this uses semantic anchors and
    nearby card containers rather than relying on one generated CSS class.
    Only same-site job-detail links are accepted.
    """
    seen = set()
    for anchor in soup.find_all("a", href=True):
        href = urllib.parse.urljoin(page_url, anchor.get("href", ""))
        parsed = urllib.parse.urlparse(href)
        path = parsed.path.rstrip("/")
        label = anchor.get_text(" ", strip=True)
        if parsed.scheme != "https" or parsed.netloc.lower() not in {"www.myjobmag.com", "myjobmag.com"}:
            continue
        if not label or len(label) < 8 or len(label) > 240:
            continue
        # Exclude navigation, search and category pages. Detail URLs on MyJobMag
        # generally have a descriptive slug and are not the known listing routes.
        if path in {"", "/jobs", "/internship"} or path.startswith(("/jobs-by-title/", "/category/", "/tag/", "/company/")):
            continue
        if path in seen:
            continue
        parent = anchor
        for _ in range(5):
            if parent.parent is None:
                break
            parent = parent.parent
            if getattr(parent, "name", None) in ("article", "li"):
                break
            classes = " ".join(parent.get("class", [])) if getattr(parent, "attrs", None) else ""
            if any(token in classes.lower() for token in ("job", "listing", "vacancy", "result", "card")):
                break
        text = parent.get_text(" ", strip=True)
        if len(text) < len(label):
            text = label
        # Avoid collecting general editorial/resource links as vacancies.
        if not any(word in (label + " " + text).lower() for word in (
            "intern", "graduate", "trainee", "analyst", "associate", "officer",
            "manager", "engineer", "assistant", "coordinator", "specialist",
            "research", "programme", "program", "executive", "consultant", "job",
        )):
            continue
        seen.add(path)
        yield {"url": href, "title": label, "card_text": text[:12000]}


def _myjobmag_metadata(card_text, title):
    text = re.sub(r"\s+", " ", card_text or "").strip()
    company = "Unknown"
    match = re.search(r"\s+at\s+(.+?)(?:\s+(?:Date Posted|Posted|Location|Featured|₦)|$)", title, re.I)
    if match:
        company = match.group(1).strip(" -|·")[:300] or company
    published = ""
    date_match = re.search(r"(?:Date Posted\s*:?\s*)?(\d{1,2}\s+[A-Za-z]+\s+\d{4}|\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}:\d{2})?)", text, re.I)
    if date_match:
        published = date_match.group(1)
    location = "Nigeria / see listing"
    loc_match = re.search(r"(?:location icon\s*)?\b(Lagos|Abuja|Oyo|Ondo|Remote|All|Nigeria|Ibadan|Port Harcourt|Ogun|Enugu|Kano|Rivers|FCT)\b(?:\s+and\s+\d+\s+other locations)?", text, re.I)
    if loc_match:
        location = loc_match.group(0).strip()
    return company, location, published


async def myjobmag(db):
    """Ingest public MyJobMag Nigeria job listings, respecting robots.txt.

    This is a conservative HTML listing integration, not an official API. It
    stores the source listing URL and a short listing excerpt; users should open
    the original listing for full requirements and application instructions.
    """
    n = 0
    completed_units = 0
    failed_units = 0
    visited_pages = set()
    async with await _client() as client:
        for path in MYJOBMAG_LISTING_PATHS:
            page_url = urllib.parse.urljoin(MYJOBMAG_BASE, path)
            if page_url in visited_pages:
                continue
            visited_pages.add(page_url)
            try:
                if not await robots_ok(page_url):
                    failed_units += 1
                    log.info("MyJobMag skipped: robots.txt disallows or cannot be checked for %s", page_url)
                    continue
                response = await client.get(page_url)
                response.raise_for_status()
                completed_units += 1
                soup = BeautifulSoup(response.text, "html.parser")
                for card in _myjobmag_listing_cards(soup, str(response.url)):
                    title = card["title"]
                    company, location, published = _myjobmag_metadata(card["card_text"], title)
                    # Keep the excerpt as provenance/context, not as a substitute
                    # for the employer's full job description.
                    description = "MyJobMag listing excerpt: " + card["card_text"]
                    n += upsert(db, "MyJobMag", card["url"], company, title,
                                location, description, card["url"], published)
                # Follow only a small number of same-site pagination links from
                # this page, with a strict per-category page cap.
                page_links = []
                for link in soup.find_all("a", href=True):
                    candidate = urllib.parse.urljoin(str(response.url), link["href"])
                    parsed = urllib.parse.urlparse(candidate)
                    if parsed.netloc.lower() not in {"www.myjobmag.com", "myjobmag.com"}:
                        continue
                    if re.search(r"(?:page|pg)[=/_-]?\d+", parsed.path + "?" + parsed.query, re.I):
                        if candidate not in visited_pages:
                            page_links.append(candidate)
                for candidate in page_links[:2]:
                    if candidate in visited_pages:
                        continue
                    visited_pages.add(candidate)
                    try:
                        if not await robots_ok(candidate):
                            failed_units += 1
                            continue
                        page_response = await client.get(candidate)
                        page_response.raise_for_status()
                        page_soup = BeautifulSoup(page_response.text, "html.parser")
                        for card in _myjobmag_listing_cards(page_soup, str(page_response.url)):
                            company, location, published = _myjobmag_metadata(card["card_text"], card["title"])
                            description = "MyJobMag listing excerpt: " + card["card_text"]
                            n += upsert(db, "MyJobMag", card["url"], company, card["title"],
                                        location, description, card["url"], published)
                    except Exception as exc:
                        failed_units += 1
                        log.warning("MyJobMag pagination failed for %s: %s", candidate, str(exc)[:180])
            except Exception as exc:
                failed_units += 1
                log.warning("MyJobMag listing failed for %s: %s", page_url, str(exc)[:180])
    if failed_units:
        raise CollectorExecutionError("MyJobMag scan was incomplete",new_records=n,completed_units=completed_units,failed_units=failed_units)
    return n


async def remoteok(db):
    n=0
    async with await _client() as c:
        data=await _get_json(c,"https://remoteok.com/api")
    for j in data:
        if isinstance(j,dict) and j.get("position"):
            n+=upsert(db,"Remote OK",j.get("id"),j.get("company"),j.get("position"),j.get("location") or "Remote",j.get("description"),j.get("url") or j.get("apply_url"),j.get("date"))
            if n>=LIMIT:break
    return n

async def remotive(db):
    # Remotive recommends no more than four requests per day. Worker enforces a 6-hour cooldown.
    n=0
    async with await _client() as c:data=await _get_json(c,"https://remotive.com/api/remote-jobs",{"limit":min(100,LIMIT)})
    for j in data.get("jobs",[]):
        n+=upsert(db,"Remotive",j.get("id"),j.get("company_name"),j.get("title"),j.get("candidate_required_location") or "Remote",j.get("description"),j.get("url"),j.get("publication_date"))
    return n

async def arbeitnow(db):
    n=0
    async with await _client() as c:data=await _get_json(c,"https://www.arbeitnow.com/api/job-board-api")
    for j in data.get("data",[])[:LIMIT]:
        n+=upsert(db,"Arbeitnow",j.get("slug") or j.get("url"),j.get("company_name"),j.get("title"),j.get("location"),j.get("description"),j.get("url"),j.get("created_at"))
    return n

async def jobicy(db):
    n=0
    async with await _client() as c:data=await _get_json(c,"https://jobicy.com/api/jobs",{"count":min(200,LIMIT)})
    for j in data.get("jobs",[])[:LIMIT]:
        n+=upsert(db,"Jobicy",j.get("id"),j.get("companyName"),j.get("jobTitle"),j.get("jobGeo") or "Remote",j.get("jobDescription"),j.get("url"),j.get("pubDate"))
    return n

async def himalayas(db):
    """Discover globally available remote roles; geography is qualified downstream.

    Do not pass a country or worldwide-only filter here. The OI eligibility and
    preference layers decide whether a listing is open to the candidate's regions.
    Himalayas locationRestrictions is an array of objects, not strings.
    """
    n = 0
    completed_units = 0
    failed_units = 0
    queries = [
        "product manager", "product operations", "growth", "business operations",
        "venture capital", "investment research", "policy analyst", "programme analyst",
        "product management internship", "growth internship", "research internship",
        "software engineering internship", "venture capital internship", "policy internship",
    ]
    async with await _client() as c:
        for term in queries:
            try:
                # No country/worldwide filter: return the global result set and let
                # OI's eligibility filters determine regional fit after ingestion.
                data = await _get_json(c, "https://himalayas.app/jobs/api/search", {
                    "q": term, "sort": "recent", "page": 1,
                })
                completed_units += 1
                jobs = data.get("jobs", []) if isinstance(data, dict) else data if isinstance(data, list) else []
                for job in jobs[:20]:
                    restrictions = job.get("locationRestrictions") or []
                    if isinstance(restrictions, list):
                        names = []
                        for item in restrictions:
                            if isinstance(item, dict):
                                name = item.get("name") or item.get("alpha2") or item.get("slug")
                                if name:
                                    names.append(str(name))
                            elif item:
                                names.append(str(item))
                        location = ", ".join(names) if names else "Worldwide / check timezone restrictions"
                    else:
                        location = str(restrictions) if restrictions else "Worldwide / check timezone restrictions"
                    timezone_restrictions = job.get("timezoneRestrictions") or []
                    if timezone_restrictions:
                        location += " | Time zones: " + ", ".join(map(str, timezone_restrictions))
                    # Himalayas publishes pubDate as a millisecond timestamp in
                    # current API responses, but older responses may be ISO text.
                    published = job.get("pubDate") or ""
                    if isinstance(published, (int, float)):
                        try:
                            published = datetime.fromtimestamp(float(published) / 1000, timezone.utc).isoformat()
                        except (OverflowError, OSError, ValueError):
                            published = ""
                    description = job.get("description") or job.get("excerpt") or ""
                    meta = []
                    if job.get("employmentType"):
                        meta.append("Employment type: " + str(job["employmentType"]))
                    seniority = job.get("seniority") or []
                    if seniority:
                        meta.append("Seniority: " + ", ".join(map(str, seniority)) if isinstance(seniority, list) else "Seniority: " + str(seniority))
                    if meta:
                        description = "\n\n".join(meta) + "\n\n" + str(description)
                    url = job.get("applicationLink") or job.get("url")
                    n += upsert(db, "Himalayas", job.get("guid"), job.get("companyName"),
                                job.get("title"), location, description, url, published)
            except Exception as exc:
                failed_units += 1
                log.warning("Himalayas query %s failed: %s", term, str(exc)[:240])
    if failed_units:
        raise CollectorExecutionError("Himalayas search was incomplete",new_records=n,completed_units=completed_units,failed_units=failed_units)
    return n


async def weworkremotely(db):
    n=0
    async with httpx.AsyncClient(timeout=TIMEOUT,headers=HEADERS,follow_redirects=True) as c:
        r=await c.get("https://weworkremotely.com/remote-jobs.rss");r.raise_for_status()
    feed=ET.fromstring(r.text)
    for item in feed.findall(".//item")[:LIMIT]:
        title=(item.findtext("title") or "").strip()
        link=(item.findtext("link") or "").strip()
        desc=BeautifulSoup(item.findtext("description") or "","html.parser").get_text(" ",strip=True)
        company=title.split(":",1)[0] if ":" in title else "Unknown"
        role=title.split(":",1)[-1].strip()
        pub=(item.findtext("pubDate") or "").strip()
        n+=upsert(db,"We Work Remotely",link,company,role,"Remote",desc,link,pub)
    return n

async def adzuna(db):
    """Search Adzuna across configured markets, rather than silently defaulting to Nigeria."""
    if not settings.adzuna_app_id or not settings.adzuna_app_key:return 0
    countries=[c.lower() for c in settings.csv(settings.adzuna_countries) if re.fullmatch(r"[a-z]{2}",c.lower())][:30]
    if not countries: return "skipped: no Adzuna countries configured"
    terms=["product manager","product operations","growth associate","business operations",
      "venture capital analyst","investment research","policy analyst","programme analyst",
      "product internship","research internship","software engineering internship","graduate programme"]
    n=0
    async with await _client() as c:
        sem=asyncio.Semaphore(4)
        async def fetch(country,term):
            async with sem:
                return country,await c.get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1",
                    params={"app_id":settings.adzuna_app_id,"app_key":settings.adzuna_app_key,
                            "results_per_page":min(50,LIMIT),"what":term})
        responses=await asyncio.gather(*(fetch(country,term) for country in countries for term in terms),return_exceptions=True)
    failed_units=0; completed_units=0
    for result in responses:
        if isinstance(result,Exception):
            failed_units+=1; continue
        country,r=result
        if r.status_code!=200:
            failed_units+=1; continue
        completed_units+=1
        for j in r.json().get("results",[]):
            location=j.get("location",{}).get("display_name","Unspecified")
            n+=upsert(db,"Adzuna · "+country.upper(),j.get("id"),j.get("company",{}).get("display_name"),
                j.get("title"),location,j.get("description"),j.get("redirect_url"),j.get("created"))
    if failed_units:
        raise CollectorExecutionError("Adzuna search was incomplete",new_records=n,completed_units=completed_units,failed_units=failed_units)
    return n

async def greenhouse(db,tokens):
    n=0
    async with await _client() as c:
        for token in tokens:
            try:
                data=await _get_json(c,f"https://boards-api.greenhouse.io/v1/boards/{urllib.parse.quote(token,safe='')}/jobs",{"content":"true"})
                for j in data.get("jobs",[]):
                    n+=upsert(db,"Greenhouse",j.get("id"),token,j.get("title"),
                        ", ".join(x.get("name","") for x in j.get("offices",[])),
                        j.get("content"),j.get("absolute_url"),j.get("updated_at"))
            except Exception as e:
                log.warning("Greenhouse board %s: %s",token,str(e)[:160]); raise CollectorExecutionError(f"Greenhouse board {token} failed", new_records=n, completed_units=max(0,tokens.index(token))) from e
    return n

async def ashby(db,boards):
    n=0
    async with await _client() as c:
        for board in boards:
            try:
                data=await _get_json(c,f"https://api.ashbyhq.com/posting-api/job-board/{urllib.parse.quote(board,safe='')}",{"includeCompensation":"true"})
                for j in data.get("jobs",[]):
                    if j.get("isListed") is False:continue
                    n+=upsert(db,"Ashby",j.get("id"),board,j.get("title"),j.get("location"),
                        j.get("descriptionPlain") or j.get("descriptionHtml"),
                        j.get("jobUrl") or j.get("applyUrl"),j.get("publishedAt"))
            except Exception as e:
                log.warning("Ashby board %s: %s",board,str(e)[:160]); raise CollectorExecutionError(f"Ashby board {board} failed", new_records=n, completed_units=max(0,boards.index(board))) from e
    return n

async def smartrecruiters(db,companies):
    """Public SmartRecruiters postings with bounded pagination and detail fallback."""
    n=0
    async with await _client() as c:
        for company in companies[:100]:
            offset=0
            try:
                while offset<1000 and n<LIMIT:
                    data=await _get_json(c,f"https://api.smartrecruiters.com/v1/companies/{urllib.parse.quote(company,safe='')}/postings",{"limit":100,"offset":offset})
                    jobs=data.get("content",[]) if isinstance(data,dict) else []
                    if not jobs: break
                    for job in jobs:
                        job_id=job.get("id"); detail=job
                        sections=(job.get("jobAd") or {}).get("sections") or {}
                        description=(sections.get("jobDescription") or {}).get("text","")
                        if not description and job_id:
                            try: detail=await _get_json(c,f"https://api.smartrecruiters.com/v1/companies/{urllib.parse.quote(company,safe='')}/postings/{urllib.parse.quote(str(job_id),safe='')}")
                            except Exception: detail=job
                        if detail is not job:
                            sections=((detail.get("jobAd") or {}).get("sections") or {})
                            description=(sections.get("jobDescription") or {}).get("text","")
                        loc=job.get("location") or {}; location=", ".join(x for x in (loc.get("city"),loc.get("region"),loc.get("country")) if x)
                        job_url=job.get("ref") or detail.get("ref")
                        n+=upsert(db,"SmartRecruiters",job_id,company,job.get("name"),location,description,job_url,job.get("releasedDate",""))
                        if n>=LIMIT: break
                    offset+=len(jobs)
                    total=int((data.get("totalFound") or 0))
                    if len(jobs)<100 or (total and offset>=total): break
            except Exception as exc:
                log.warning("SmartRecruiters company %s: %s",company,str(exc)[:160]); raise CollectorExecutionError(f"SmartRecruiters company {company} failed", new_records=n, completed_units=max(0,companies.index(company))) from exc
    return n

async def recruitee(db,companies):
    """Public Recruitee offer feeds for explicitly configured company subdomains."""
    n=0
    async with await _client() as c:
        for company in companies[:100]:
            try:
                data=await _get_json(c,f"https://{urllib.parse.quote(company,safe='')}.recruitee.com/api/offers/")
                for job in data.get("offers",[]):
                    location=job.get("location") or {}; loc=", ".join(x for x in (location.get("city"),location.get("country")) if x)
                    n+=upsert(db,"Recruitee",job.get("id"),company,job.get("title"),loc,job.get("description",""),job.get("careers_url") or job.get("careers_apply_url",""),job.get("published_at",""))
            except Exception as exc:
                log.warning("Recruitee company %s: %s",company,str(exc)[:160]); raise CollectorExecutionError(f"Recruitee company {company} failed", new_records=n, completed_units=max(0,companies.index(company))) from exc
    return n

async def lever(db,sites):
    n=0
    async with await _client() as c:
        for site in sites:
            for region in ("global","eu"):
                try:
                    host="api.lever.co" if region=="global" else "api.eu.lever.co"
                    data=await _get_json(c,f"https://{host}/v0/postings/{urllib.parse.quote(site,safe='')}",{"mode":"json"})
                    for j in data if isinstance(data,list) else []:
                        cats=j.get("categories") or {}
                        n+=upsert(db,"Lever",j.get("id"),site,j.get("text"),
                            cats.get("location"),j.get("descriptionPlain") or j.get("description"),
                            j.get("hostedUrl"),j.get("createdAt"))
                    break
                except Exception as e:
                    if region=="eu":
                        log.warning("Lever site %s: %s",site,str(e)[:160])
                        raise CollectorExecutionError(f"Lever site {site} failed in both regions", new_records=n, completed_units=max(0,sites.index(site))) from e
    return n

# Additional public ATS job-board integrations. These are employer-board scoped:
# each configured slug identifies one employer, never the entire ATS customer base.
def _as_list(payload, *keys):
    if isinstance(payload, list): return payload
    if isinstance(payload, dict):
        for key in keys:
            value=payload.get(key)
            if isinstance(value,list): return value
    return []

def _plain(value):
    if isinstance(value, dict):
        return str(value.get("name") or value.get("label") or value.get("value") or "")
    if isinstance(value, list): return ", ".join(x for x in (_plain(v) for v in value) if x)
    return str(value or "")

async def workable(db, accounts):
    n=0
    async with await _client() as c:
        for account in accounts[:100]:
            try:
                data=await _get_json(c,f"https://apply.workable.com/api/v1/widget/accounts/{urllib.parse.quote(account,safe='')}",{"details":"true"})
                jobs=_as_list(data,"jobs","results")
                company=(data.get("name") if isinstance(data,dict) else None) or account
                for j in jobs[:LIMIT]:
                    loc=j.get("location") or {}
                    location=", ".join(x for x in (_plain(loc.get("city")),_plain(loc.get("country")),_plain(loc.get("location_str"))) if x) or _plain(loc) or "Not specified"
                    url=j.get("url") or j.get("application_url") or j.get("shortlink")
                    n+=upsert(db,"Workable",j.get("shortcode") or j.get("id"),company,j.get("title"),location,j.get("description") or j.get("description_html"),url,j.get("published_on") or j.get("created_at"))
            except Exception as exc:
                log.warning("Workable account %s: %s",account,str(exc)[:160]); raise CollectorExecutionError(f"Workable account {account} failed", new_records=n, completed_units=max(0,accounts.index(account))) from exc
    return n

async def personio(db, accounts):
    n=0
    async with await _client() as c:
        for account in accounts[:100]:
            try:
                url=f"https://{urllib.parse.quote(account,safe='')}.jobs.personio.de/xml"
                response=await c.get(url,params={"language":"en"}); response.raise_for_status()
                root=ET.fromstring(response.text)
                for j in root.findall('.//position')[:LIMIT]:
                    def val(name):
                        node=j.find(name)
                        return ''.join(node.itertext()).strip() if node is not None else ''
                    title=val('name') or val('title'); job_url=val('url') or val('jobUrl')
                    company=val('subcompany') or account
                    location=' · '.join(x for x in (val('office'),val('officeCity'),val('officeCountry')) if x) or 'Not specified'
                    description=val('jobDescriptions') or val('description')
                    n+=upsert(db,"Personio",val('id') or job_url,company,title,location,description,job_url,val('createdAt'))
            except Exception as exc:
                log.warning("Personio account %s: %s",account,str(exc)[:160]); raise CollectorExecutionError(f"Personio account {account} failed", new_records=n, completed_units=max(0,accounts.index(account))) from exc
    return n

async def workday(db, boards):
    """Workday public CXS boards; config entries are tenant|site|tenant.wdN.myworkdayjobs.com."""
    n=0
    async with await _client() as c:
        for entry in boards[:100]:
            parts=[x.strip() for x in entry.split('|')]
            if len(parts)!=3: log.warning("Workday board config must be tenant|site|host"); continue
            tenant,site,host=parts
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',tenant) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',site) or not re.fullmatch(r'[A-Za-z0-9.-]{1,200}',host) or not host.endswith('.myworkdayjobs.com'):
                log.warning("Workday board config rejected by validation"); continue
            endpoint=f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
            offset=0; page_size=20; pages=0
            try:
                while pages<10 and n<LIMIT:
                    response=await c.post(endpoint,json={"appliedFacets":{},"limit":page_size,"offset":offset,"searchText":""},headers={"Content-Type":"application/json"}); response.raise_for_status(); data=response.json()
                    jobs=_as_list(data,"jobPostings")
                    if not jobs: break
                    for j in jobs:
                        ext=j.get("externalPath") or j.get("externalUrl") or ''
                        job_url=ext if str(ext).startswith('https://') else f"https://{host}/{site}{ext if str(ext).startswith('/') else '/'+str(ext)}"
                        loc=j.get("locationsText") or j.get("location") or 'Not specified'
                        n+=upsert(db,"Workday",j.get("bulletFields",[None])[0] if j.get("bulletFields") else job_url,tenant,j.get("title"),loc,j.get("jobDescription") or j.get("description"),job_url,j.get("postedOn"))
                    offset+=len(jobs); pages+=1
                    total=int(data.get("total",0) or 0)
                    if len(jobs)<page_size or (total and offset>=total): break
            except Exception as exc:
                log.warning("Workday board %s/%s: %s",tenant,site,str(exc)[:160]); raise CollectorExecutionError(f"Workday board {tenant}/{site} failed", new_records=n, completed_units=max(0,boards.index(entry))) from exc
    return n

async def bamboohr(db, companies):
    n=0
    async with await _client() as c:
        for company in companies[:100]:
            try:
                data=await _get_json(c,f"https://{urllib.parse.quote(company,safe='')}.bamboohr.com/careers/list")
                for j in _as_list(data,"result","jobs")[:LIMIT]:
                    job_url=j.get("applyUrl") or j.get("url")
                    loc=j.get("location") or {}
                    location=", ".join(x for x in (_plain(loc.get("city")),_plain(loc.get("state")),_plain(loc.get("country"))) if x) or _plain(loc) or 'Not specified'
                    n+=upsert(db,"BambooHR",j.get("id") or job_url,company,j.get("jobTitle") or j.get("title"),location,j.get("jobDescription") or j.get("description"),job_url,j.get("datePosted"))
            except Exception as exc:
                log.warning("BambooHR company %s: %s",company,str(exc)[:160]); raise CollectorExecutionError(f"BambooHR company {company} failed", new_records=n, completed_units=max(0,companies.index(company))) from exc
    return n

async def breezy(db, boards):
    n=0
    async with await _client() as c:
        for board in boards[:100]:
            try:
                data=await _get_json(c,f"https://{urllib.parse.quote(board,safe='')}.breezy.hr/json")
                for j in _as_list(data,"jobs")[:LIMIT]:
                    loc=j.get("location") or {}
                    location=", ".join(x for x in (_plain(loc.get("city")),_plain(loc.get("state")),_plain(loc.get("country"))) if x) or _plain(loc) or 'Not specified'
                    job_url=j.get("url") or j.get("apply_url")
                    n+=upsert(db,"Breezy HR",j.get("id") or job_url, j.get("company") or board,j.get("name") or j.get("title"),location,j.get("description"),job_url,j.get("published_date") or j.get("created_at"))
            except Exception as exc:
                log.warning("Breezy board %s: %s",board,str(exc)[:160]); raise CollectorExecutionError(f"Breezy board {board} failed", new_records=n, completed_units=max(0,boards.index(board))) from exc
    return n

async def teamtailor(db, feeds):
    n=0
    async with await _client() as c:
        for feed in feeds[:100]:
            try:
                p=urllib.parse.urlparse(feed)
                if p.scheme!='https' or not p.hostname or not p.path.endswith('jobs.rss'):
                    raise ValueError('Teamtailor feed must be an HTTPS jobs.rss URL')
                _assert_public_https(feed)
                response=await c.get(feed,headers={"Accept":"application/rss+xml, application/xml, text/xml"}); response.raise_for_status()
                root=ET.fromstring(response.text)
                for item in root.findall('.//item')[:LIMIT]:
                    title=(item.findtext('title') or '').strip(); url=(item.findtext('link') or '').strip()
                    description=item.findtext('description') or ''
                    company=root.findtext('.//channel/title') or p.hostname
                    n+=upsert(db,"Teamtailor",item.findtext('guid') or url,company,title,'Not specified',description,url,item.findtext('pubDate') or '')
            except Exception as exc:
                log.warning("Teamtailor feed %s: %s",feed[:100],str(exc)[:160]); raise CollectorExecutionError(f"Teamtailor feed {feed[:100]} failed", new_records=n, completed_units=max(0,feeds.index(feed))) from exc
    return n

async def rippling(db, boards):
    n=0
    async with await _client() as c:
        for board in boards[:100]:
            try:
                page=1; pages=1
                while page<=min(10,pages) and n<LIMIT:
                    data=await _get_json(c,f"https://ats.rippling.com/api/v2/board/{urllib.parse.quote(board,safe='')}/jobs",{"page":page})
                    jobs=_as_list(data,"jobs","data")
                    pages=int(data.get("totalPages",1) or 1) if isinstance(data,dict) else 1
                    for j in jobs:
                        loc=j.get("location") or {}
                        location=", ".join(x for x in (_plain(loc.get("city")),_plain(loc.get("state")),_plain(loc.get("country"))) if x) or _plain(loc) or 'Not specified'
                        url=j.get("url") or j.get("applyUrl") or j.get("jobUrl")
                        n+=upsert(db,"Rippling",j.get("id") or url,board,j.get("title"),location,j.get("description"),url,j.get("createdAt") or j.get("publishedAt"))
                    if not jobs: break
                    page+=1
            except Exception as exc:
                log.warning("Rippling board %s: %s",board,str(exc)[:160]); raise CollectorExecutionError(f"Rippling board {board} failed", new_records=n, completed_units=max(0,boards.index(board))) from exc
    return n

async def usajobs(db, api_key, user_agent):
    """USAJOBS API requires an approved API key and contact email/user-agent."""
    if not api_key or not user_agent: return 0
    n=0
    async with await _client() as c:
        for page in range(1,4):
            try:
                response=await c.get('https://data.usajobs.gov/api/Search',params={"Page":page,"ResultsPerPage":100},headers={"Host":"data.usajobs.gov","User-Agent":user_agent,"Authorization-Key":api_key}); response.raise_for_status()
                data=response.json().get('SearchResult',{}).get('SearchResultItems',[])
                for item in data:
                    j=item.get('MatchedObjectDescriptor') or {}
                    locations=j.get('PositionLocation') or []
                    location=', '.join(x.get('LocationName','') for x in locations) or 'United States'
                    n+=upsert(db,"USAJOBS",j.get('PositionID'),j.get('OrganizationName'),j.get('PositionTitle'),location,j.get('UserArea',{}).get('Details',{}).get('JobSummary',''),j.get('PositionURI'),j.get('PublicationStartDate'))
                if len(data)<100: break
            except Exception as exc: log.warning("USAJOBS API page %s: %s",page,str(exc)[:160]); raise CollectorExecutionError(f"USAJOBS API page {page} failed", new_records=n, completed_units=max(0,page-1)) from exc
    return n


def _assert_public_https(url):
    """Validate an HTTPS URL and report exactly why validation fails."""
    import logging

    logger = logging.getLogger(__name__)

    if url is None:
        raise ValueError("Website URL is missing.")

    url = str(url).strip()

    try:
        p = urllib.parse.urlparse(url)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"URL parsing failed: {exc}") from exc

    logger.info(
        "Company URL validation | url=%r | scheme=%r | hostname=%r | port=%r",
        url,
        p.scheme,
        p.hostname,
        p.port,
    )

    if p.scheme.lower() != "https" or not p.hostname:
        raise ValueError(
            f"Invalid HTTPS URL: scheme={p.scheme!r}, hostname={p.hostname!r}"
        )

    if p.username or p.password or p.port not in (None, 443):
        raise ValueError("Credentials and non-standard ports are blocked.")

    hostname = p.hostname.lower().rstrip(".")

    if (
        hostname in {"localhost", "localhost.localdomain"}
        or hostname.endswith((".local", ".internal"))
    ):
        raise ValueError(f"Private hostname blocked: {hostname}")

    try:
        answers = socket.getaddrinfo(
            hostname,
            None,
            type=socket.SOCK_STREAM,
        )

        addresses = {answer[4][0] for answer in answers}

        logger.info(
            "Company URL DNS results | hostname=%s | addresses=%s",
            hostname,
            sorted(addresses),
        )

        if not addresses:
            raise ValueError("Career-page hostname returned no addresses.")

        for address in addresses:
            ip = ipaddress.ip_address(address)

            if not ip.is_global:
                raise ValueError(
                    f"Private or non-public destination blocked: {address}"
                )

    except socket.gaierror as exc:
        raise ValueError(
            f"Career-page hostname could not be resolved: {hostname}"
        ) from exc

    return p


async def _bounded_get(client, url, *, max_bytes=2_000_000):
    """Fetch a bounded response body and verify the connected peer is public.

    Reads raw wire bytes via aiter_raw() so httpx never attempts automatic
    decompression. Manually decompresses gzip/deflate based on the
    Content-Encoding header. Strips Content-Encoding and Content-Length from
    the rebuilt response to prevent httpx from double-decoding the body.
    """
    async with client.stream("GET", url) as response:
        # httpcore exposes the connected socket address. Reject a private peer
        # even if DNS changed between preflight and connection establishment.
        stream=response.extensions.get("network_stream")
        if stream:
            try:
                peer=stream.get_extra_info("server_addr")
                peer_ip=peer[0] if isinstance(peer,tuple) else str(peer)
                if peer_ip and not ipaddress.ip_address(peer_ip).is_global:
                    raise ValueError("Connected destination resolved to a non-public address.")
            except (ValueError,TypeError):
                raise ValueError("Connected destination could not be verified as public.")
        if response.status_code >= 400:
            response.raise_for_status()
        
        # Read raw, still-compressed wire bytes. No automatic decoding.
        chunks=[]; size=0
        try:
            async for chunk in response.aiter_raw():
                size+=len(chunk)
                if size>max_bytes:
                    raise ValueError("Remote response exceeded the allowed size limit.")
                chunks.append(chunk)
        except Exception as exc:
            raise ValueError(f"Could not read response body: {exc}") from exc
        
        raw_bytes = b"".join(chunks)
        
        # Manually decompress based on Content-Encoding.
        # Fall back to raw bytes if decompression fails for any reason.
        encoding = response.headers.get("content-encoding", "").lower()
        body = raw_bytes
        try:
            if encoding == "gzip":
                body = gzip.decompress(raw_bytes)
            elif encoding == "deflate":
                body = zlib.decompress(raw_bytes)
            # Unknown encodings (br, zstd) are left as raw bytes; the caller
            # will get garbage text if they try to parse it, but no crash.
        except Exception as exc:
            log.warning("Manual decompression failed for %s (encoding=%s): %s", url, encoding, exc)
            body = raw_bytes
        
        # CRITICAL: Strip Content-Encoding and Content-Length.
        # We've already decoded the body. If we leave these headers in place,
        # httpx will try to decode again when the new Response is constructed,
        # raising "Error -3: incorrect header check".
        safe_headers = {
            k: v for k, v in response.headers.items()
            if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")
        }
        
        return httpx.Response(
            response.status_code,
            headers=safe_headers,
            content=body,
            request=response.request,
        )

async def robots_ok(url):
    p=_assert_public_https(url)
    try:
        async with httpx.AsyncClient(timeout=8,headers=HEADERS,transport=_PinnedAsyncHTTPTransport()) as c:
            r=await _bounded_get(c,f"{p.scheme}://{p.netloc}/robots.txt",max_bytes=256_000)
            if r.status_code>=300:return False
            rp=urllib.robotparser.RobotFileParser();rp.parse(r.text.splitlines())
            return rp.can_fetch(UA,url)
    except Exception:return False

async def _safe_career_get(url):
    current=url
    async with httpx.AsyncClient(timeout=httpx.Timeout(12.0,connect=5.0),headers=HEADERS,transport=_PinnedAsyncHTTPTransport()) as c:
        for _ in range(6):
            _assert_public_https(current)
            response=await _bounded_get(c,current,max_bytes=2_000_000)
            if response.status_code in (301,302,303,307,308) and response.headers.get("location"):
                current=urllib.parse.urljoin(current,response.headers["location"])
                continue
            _assert_public_https(str(response.url))
            return response
    raise ValueError("Too many redirects while opening employer careers page.")


async def career_page(
    db,
    watch,
    *,
    response=None,
    include_generic_links=True,
):
    """Discover vacancies from an employer's public careers page.

    Uses existing ATS collectors and the supplied database adapter.

    When response is supplied, the caller is responsible for having
    validated the original URL, checked robots.txt and safely fetched
    the page. This avoids fetching the same page twice during manual scans.

    Generic same-site links remain available for scheduled company watches,
    but can be disabled for manual scans to avoid indexing navigation links
    as vacancies.
    """

    if response is None and watch.last_scanned_at:
        last = watch.last_scanned_at

        last = (
            last.replace(tzinfo=timezone.utc)
            if last.tzinfo is None
            else last
        )

        if (
            datetime.now(timezone.utc) - last
            < timedelta(hours=6)
        ):
            return "skipped: six-hour company-watch cooldown"

    if response is None:
        try:
            _assert_public_https(watch.career_url)

        except Exception as exc:
            watch.last_error = str(exc)
            watch.last_scanned_at = datetime.now(timezone.utc)
            return "error: " + str(exc)[:160]

        if not await robots_ok(watch.career_url):
            watch.last_error = (
                "robots.txt disallows access or could not be checked"
            )
            watch.last_scanned_at = datetime.now(timezone.utc)

            return "error: " + watch.last_error

    new_records = 0
    errors = []
    processed_boards = set()

    try:
        page = response or await _safe_career_get(
            watch.career_url
        )

        page.raise_for_status()

        final_url = str(page.url)
        base = _assert_public_https(final_url)

        if "text/html" not in page.headers.get(
            "content-type",
            "text/html",
        ).lower():
            raise ValueError(
                "Company careers page did not return HTML."
            )

        soup = BeautifulSoup(
            page.text[:2_000_000],
            "html.parser",
        )

        base_hostname = (base.hostname or "").lower().rstrip(".")

        async def collect_once(provider, board, collector):
            """Run each recognized employer board only once."""
            nonlocal new_records

            board = str(board or "").strip()

            if not board:
                return

            key = (
                provider.casefold(),
                board.casefold(),
            )

            if key in processed_boards:
                return

            processed_boards.add(key)

            try:
                count = await collector(db, [board])
                new_records += int(count or 0)

            except Exception as exc:
                # Some collectors report records successfully ingested
                # before a later page or request failed.
                new_records += int(
                    getattr(exc, "new_records", 0) or 0
                )

                message = (
                    f"{provider} board {board}: "
                    f"{str(exc)[:250]}"
                )

                errors.append(message)

                log.warning(
                    "Company ATS collection failed | %s",
                    message,
                    exc_info=True,
                )

        for anchor in soup.find_all("a", href=True):
            absolute = urllib.parse.urljoin(
                final_url,
                anchor["href"],
            )

            try:
                parsed = urllib.parse.urlparse(absolute)
            except (TypeError, ValueError):
                continue

            if (
                parsed.scheme.lower() != "https"
                or not parsed.hostname
            ):
                continue

            host = parsed.hostname.lower().rstrip(".")
            path = [
                segment
                for segment in parsed.path.strip("/").split("/")
                if segment
            ]

            # Greenhouse
            if host in {
                "boards.greenhouse.io",
                "job-boards.greenhouse.io",
            } and path:
                await collect_once(
                    "Greenhouse",
                    path[0],
                    greenhouse,
                )

            # Ashby
            elif host == "jobs.ashbyhq.com" and path:
                await collect_once(
                    "Ashby",
                    path[0],
                    ashby,
                )

            # Lever
            elif host in {
                "jobs.lever.co",
                "jobs.eu.lever.co",
            } and path:
                await collect_once(
                    "Lever",
                    path[0],
                    lever,
                )

            # Workable
            elif host == "apply.workable.com" and path:
                await collect_once(
                    "Workable",
                    path[0],
                    workable,
                )

            # SmartRecruiters
            elif host in {
                "jobs.smartrecruiters.com",
                "careers.smartrecruiters.com",
            } and path:
                await collect_once(
                    "SmartRecruiters",
                    path[0],
                    smartrecruiters,
                )

            # Recruitee
            elif (
                host.endswith(".recruitee.com")
                and host.count(".") >= 2
            ):
                await collect_once(
                    "Recruitee",
                    host.split(".")[0],
                    recruitee,
                )

            # Personio
            elif (
                host.endswith(".jobs.personio.de")
                or host.endswith(".jobs.personio.com")
            ):
                await collect_once(
                    "Personio",
                    host.split(".")[0],
                    personio,
                )

            # Breezy HR
            elif host.endswith(".breezy.hr"):
                await collect_once(
                    "Breezy HR",
                    host.split(".")[0],
                    breezy,
                )

            # BambooHR
            elif host.endswith(".bamboohr.com"):
                await collect_once(
                    "BambooHR",
                    host.split(".")[0],
                    bamboohr,
                )

            # Rippling
            elif host == "ats.rippling.com" and path:
                await collect_once(
                    "Rippling",
                    path[0],
                    rippling,
                )

            # Workday
            elif re.fullmatch(
                r"[a-z0-9-]+\.wd\d+\.myworkdayjobs\.com",
                host,
            ) and path:
                tenant = host.split(".")[0]

                # Typical Workday URLs use:
                # /en-US/CompanyCareers
                # The site identifier is the segment after the locale.
                if (
                    len(path) >= 2
                    and re.fullmatch(
                        r"[a-z]{2}-[A-Z]{2}",
                        path[0],
                    )
                ):
                    site = path[1]
                else:
                    site = path[0]

                board = f"{tenant}|{site}|{host}"

                await collect_once(
                    "Workday",
                    board,
                    workday,
                )

            # Optional same-site fallback.
            # Manual scans should disable this because a generic career
            # navigation link is not evidence of an actual vacancy.
            elif (
                include_generic_links
                and host == base_hostname
            ):
                label = anchor.get_text(" ", strip=True)

                if (
                    len(label) > 5
                    and any(
                        term in (
                            label + " " + absolute
                        ).lower()
                        for term in (
                            "career",
                            "vacanc",
                            "job opening",
                            "apply now",
                            "open roles",
                            "job/",
                        )
                    )
                ):
                    new_records += upsert(
                        db,
                        "Company career page",
                        absolute,
                        watch.name,
                        label,
                        "Company site",
                        (
                            "Discovered from employer careers page. "
                            "Open the original source for full requirements."
                        ),
                        absolute,
                    )

        watch.last_error = "; ".join(errors)[:500]

    except Exception as exc:
        watch.last_error = str(exc)[:500]

        log.exception(
            "Company careers-page scan failed | "
            "company=%s | url=%s",
            watch.name,
            watch.career_url,
        )

    watch.last_scanned_at = datetime.now(timezone.utc)

    return new_records


BRAVE_WEB_QUERIES = [
    '("product manager" OR "product operations" OR "growth associate" OR "GTM") (remote OR distributed) jobs internship',
    '("strategy analyst" OR "chief of staff" OR "founder associate" OR "venture capital analyst" OR "investment research") jobs fellowship',
    '("policy analyst" OR "research assistant" OR "development programme" OR "graduate trainee") opportunities',
    '(internship OR fellowship OR "graduate programme") technology research policy',
]
BRAVE_CONTEXT_QUERIES = [
    'recent official employer career pages and job postings for product, growth, strategy and go-to-market roles worldwide',
    'recent venture capital, investment research, policy and development institution analyst internships or fellowships worldwide',
    'recent internships, research assistantships, graduate programmes and early career opportunities at official employer sites worldwide',
]
BRAVE_NEWS_QUERIES = [
    '(hiring OR recruitment OR "join our team") technology internship fellowship',
    '(internship OR fellowship OR "graduate programme") employer announcement',
]


def _brave_headers():
    return {"User-Agent": UA, "X-Subscription-Token": settings.brave_search_api_key,
            "Accept": "application/json", "Accept-Encoding": "gzip"}


def _brave_error_detail(exc):
    """Include Brave's validation response body so rejected parameters are diagnosable."""
    response = getattr(exc, "response", None)
    if response is not None:
        try:
            detail = response.text.strip()
            if detail:
                return f"HTTP {response.status_code}: {detail[:700]}"
        except Exception:
            pass
    return str(exc)[:700]


async def _brave_get_json(client, endpoint, params):
    """Call a Brave endpoint with bounded retries for transient failures only."""
    last_error = None
    for attempt in range(3):
        try:
            response = await client.get(endpoint, params=params)
            # Lightweight test doubles and compatible transports may omit
            # status_code; a successful raise_for_status() is then sufficient.
            status_code = getattr(response, "status_code", 200)
            if status_code == 429 or status_code >= 500:
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = min(8.0, max(1.0, float(retry_after))) if retry_after else 2 ** attempt
                except ValueError:
                    delay = 2 ** attempt
                last_error = httpx.HTTPStatusError(
                    f"Brave transient HTTP {status_code}: {getattr(response, 'text', '')[:400]}",
                    request=getattr(response, "request", None), response=response)
                if attempt < 2:
                    await asyncio.sleep(delay)
                    continue
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            last_error = exc
            status = exc.response.status_code if exc.response is not None else 0
            if status != 429 and status < 500:
                raise
            if attempt < 2:
                await asyncio.sleep(2 ** attempt)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            last_error = exc
            if attempt < 2:
                await asyncio.sleep(2 ** attempt)
    if last_error:
        raise last_error
    raise RuntimeError("Brave request failed without a response")


def _brave_listing_signal(title, description, url=""):
    text = f"{title} {description} {url}".lower()
    return any(term in text for term in (
        "apply now", "apply here", "job opening", "job opportunity", "vacancy", "recruitment",
        "intern", "fellowship", "graduate programme", "graduate program", "research assistant",
        "analyst", "associate", "product manager", "growth manager", "policy officer",
        "we are hiring", "we're hiring", "join our team", "open position",
        "career opportunity", "applications are open",
    ))


async def brave_web_discovery(db):
    """Broad, human-readable Brave search for opportunity URLs and snippets."""
    if not settings.brave_search_api_key:
        return 0
    n = 0
    completed_units = 0
    failed_units = 0
    async with httpx.AsyncClient(timeout=TIMEOUT, headers=_brave_headers()) as c:
        for q in BRAVE_WEB_QUERIES:
            try:
                payload = await _brave_get_json(c, "https://api.search.brave.com/res/v1/web/search", {
                    "q": q, "count": 20, "freshness": "pm", "country": "ALL", "search_lang": "en"
                })
                completed_units += 1
                for item in payload.get("web", {}).get("results", []):
                    url = item.get("url", "")
                    title = item.get("title", "")
                    snippet = item.get("description", "")
                    if not url or not title:
                        continue
                    domain = urllib.parse.urlparse(url).netloc.lower()
                    source = "Brave web search"
                    for d, label in [
                        ("opportunitydesk.org", "Opportunity Desk"), ("wellfound.com", "Wellfound search result"),
                        ("indeed.com", "Indeed search result"), ("linkedin.com", "LinkedIn search result"),
                        ("boards.greenhouse.io", "Greenhouse search result"), ("jobs.ashbyhq.com", "Ashby search result"),
                        ("jobs.lever.co", "Lever search result")]:
                        if d in domain:
                            source = label
                            break
                    n += upsert(db, source, url, domain, title, "See original listing", snippet, url,
                                item.get("page_age", ""))
            except Exception as e:
                log.warning("Brave web query failed: %s", _brave_error_detail(e))
    if failed_units:
        raise CollectorExecutionError("Brave web search scan was incomplete",new_records=n,completed_units=completed_units,failed_units=failed_units)
    return n


async def brave_llm_context_discovery(db):
    """Search and ingest Brave's pre-extracted page chunks without browser scraping."""
    if not settings.brave_search_api_key:
        return 0
    n = 0
    completed_units = 0
    failed_units = 0
    async with httpx.AsyncClient(timeout=TIMEOUT, headers=_brave_headers()) as c:
        for q in BRAVE_CONTEXT_QUERIES:
            try:
                # Request the global index. Geographic fit is intentionally not
                # decided by Brave; OI's downstream eligibility filters handle it.
                payload = await _brave_get_json(c, "https://api.search.brave.com/res/v1/llm/context", {
                    "q": q, "country": "ALL", "search_lang": "en", "freshness": "pm",
                    "count": 10, "maximum_number_of_urls": 10,
                    "maximum_number_of_tokens": 4096, "maximum_number_of_tokens_per_url": 1024,
                    "context_threshold_mode": "balanced", "enable_source_metadata": True,
                })
                completed_units += 1
                for item in payload.get("grounding", {}).get("generic", []):
                    url = item.get("url", "")
                    title = item.get("title", "")
                    snippets = item.get("snippets", [])
                    description = "\n\n".join(str(x) for x in snippets if x)[:30000]
                    if not url or not title or not description:
                        continue
                    if not _brave_listing_signal(title, description, url):
                        continue
                    parsed = urllib.parse.urlparse(url)
                    source_meta = payload.get("sources", {}).get(url, {})
                    age = source_meta.get("age", [])
                    published = age[3] if isinstance(age, list) and len(age) > 3 else ""
                    n += upsert(db, "Brave LLM context", url, source_meta.get("hostname") or parsed.netloc,
                                title, "See original listing", description, url, published)
            except Exception as e:
                failed_units += 1
                log.warning("Brave LLM context query failed: %s", _brave_error_detail(e))
    if failed_units:
        raise CollectorExecutionError("Brave LLM context scan was incomplete",new_records=n,completed_units=completed_units,failed_units=failed_units)
    return n


async def brave_news_discovery(db):
    """Experimental news-index discovery, filtered to likely recruitment announcements."""
    if not settings.brave_search_api_key:
        return 0
    n = 0
    completed_units = 0
    failed_units = 0
    async with httpx.AsyncClient(timeout=TIMEOUT, headers=_brave_headers()) as c:
        for q in BRAVE_NEWS_QUERIES:
            try:
                payload = await _brave_get_json(c, "https://api.search.brave.com/res/v1/news/search", {
                    "q": q, "count": 20, "freshness": "pw", "country": "ALL", "search_lang": "en"
                })
                completed_units += 1
                for item in payload.get("results", []):
                    url = item.get("url", "")
                    title = item.get("title", "")
                    description = item.get("description", "")
                    if not url or not title or not _brave_listing_signal(title, description, url):
                        continue
                    domain = urllib.parse.urlparse(url).netloc.lower()
                    n += upsert(db, "Brave news search", url, domain, title, "See original announcement",
                                description, url, item.get("page_age") or item.get("published", ""))
            except Exception as e:
                log.warning("Brave news query failed: %s", _brave_error_detail(e))
    return n

async def discover(db,force=False):
    """Dispatch to Firestore-native or historical relational discovery."""
    if not hasattr(db, "bind"):
        from app.services.persistence.firestore_discovery import discover_firestore
        return await discover_firestore(db,force=force)
    from sqlalchemy import text as sql_text
    from app.legacy.models import Job, CompanyWatch, DiscoveryRun
    """Serialize scans across the web and worker services when using PostgreSQL."""
    lock_conn=None
    locked=False
    try:
        if db.bind.dialect.name=="postgresql":
            lock_conn=db.connection()
            locked=bool(lock_conn.execute(sql_text("SELECT pg_try_advisory_lock(8172634)")).scalar())
            if not locked:
                log.info("Discovery scan skipped: another service owns the advisory lock.")
                return {"skipped":"another discovery scan is already running"}
        return await _discover_locked(db,force=force)
    finally:
        if locked and lock_conn is not None:
            try:lock_conn.execute(sql_text("SELECT pg_advisory_unlock(8172634)"))
            except Exception:log.exception("Could not release discovery advisory lock")

async def _discover_locked(db,force=False):
    _PENDING_URLS.clear(); _PENDING_DEDUP.clear()
    run=DiscoveryRun(status="running");db.add(run);db.commit()
    stats={}
    history=db.query(DiscoveryRun).filter(DiscoveryRun.status=="complete").order_by(DiscoveryRun.finished_at.desc()).limit(200).all()
    def last_success_for(source):
        for prior in history:
            try:value=json.loads(prior.source_results or "{}").get(source)
            except Exception:value=None
            if isinstance(value,int) and prior.finished_at:
                stamp=prior.finished_at
                return stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp
        return None
    def last_attempt_for(source):
        for prior in history:
            try: results_for_run=json.loads(prior.source_results or "{}")
            except Exception: results_for_run={}
            if source in results_for_run and prior.finished_at:
                stamp=prior.finished_at
                return stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp
        return None
    def source_due(source, hours):
        # Cool down failures too, otherwise a broken credential or exhausted quota
        # would be retried on every 30-minute worker cycle.
        last=last_attempt_for(source)
        return force or not last or datetime.now(timezone.utc)-last >= timedelta(hours=hours)
    tasks=[
      ("Remote OK",remoteok(db)),
      ("Arbeitnow",arbeitnow(db) if settings.arbeitnow_enabled else asyncio.sleep(0,result=0)),
      ("Jobicy",jobicy(db) if settings.jobicy_enabled else asyncio.sleep(0,result=0)),
      ("We Work Remotely",weworkremotely(db) if settings.weworkremotely_enabled else asyncio.sleep(0,result=0)),
      ("Adzuna",adzuna(db)),
      ("Greenhouse",greenhouse(db,settings.csv(settings.greenhouse_board_tokens))),
      ("Ashby",ashby(db,settings.csv(settings.ashby_board_names))),
      ("Lever",lever(db,settings.csv(settings.lever_sites))),
      ("SmartRecruiters",smartrecruiters(db,settings.csv(settings.smartrecruiters_companies))),
      ("Recruitee",recruitee(db,settings.csv(settings.recruitee_companies))),
      ("Workable",workable(db,settings.csv(settings.workable_accounts))),
      ("Personio",personio(db,settings.csv(settings.personio_accounts))),
      ("Workday",workday(db,settings.csv(settings.workday_boards))),
      ("BambooHR",bamboohr(db,settings.csv(settings.bamboohr_companies))),
      ("Breezy HR",breezy(db,settings.csv(settings.breezy_boards))),
      ("Teamtailor",teamtailor(db,settings.csv(settings.teamtailor_feeds))),
      ("Rippling",rippling(db,settings.csv(settings.rippling_boards))),
      ("USAJOBS",usajobs(db,settings.usajobs_api_key,settings.usajobs_user_agent)),
    ]
    brave_hours=max(1,min(168,int(settings.brave_scan_interval_hours or 24)))
    brave_sources=[
        ("Brave web search", brave_web_discovery),
        ("Brave LLM context", brave_llm_context_discovery),
        ("Brave news search", brave_news_discovery),
    ]
    if settings.brave_search_api_key:
        for name,func in brave_sources:
            if source_due(name,brave_hours):
                tasks.append((name,func(db)))
            else:
                stats[name]=f"skipped: {brave_hours}-hour cooldown"
    else:
        for name,_ in brave_sources:
            stats[name]="skipped: API key not configured"
    remotive_last=last_success_for("Remotive")
    if not remotive_last or datetime.now(timezone.utc)-remotive_last>timedelta(hours=6):
        tasks.append(("Remotive",remotive(db)))
    else:stats["Remotive"]="skipped: six-hour rate-limit cooldown"
    himalayas_last=last_success_for("Himalayas")
    if settings.himalayas_enabled and (not himalayas_last or datetime.now(timezone.utc)-himalayas_last>timedelta(hours=24)):
        tasks.append(("Himalayas",himalayas(db)))
    elif settings.himalayas_enabled:
        stats["Himalayas"]="skipped: 24-hour refresh cooldown"
    # MyJobMag is a high-value Nigeria/Africa source. Refresh daily; the
    # collector respects robots.txt and keeps the original listing URL.
    myjobmag_last=last_attempt_for("MyJobMag")
    if source_due("MyJobMag", 24):
        tasks.append(("MyJobMag", myjobmag(db)))
    else:
        stats["MyJobMag"]="skipped: 24-hour refresh cooldown"
    results=await asyncio.gather(*(task for _,task in tasks),return_exceptions=True)
    for (name,_),result in zip(tasks,results):
        stats[name]=("error: "+str(result)[:180]) if isinstance(result,Exception) else int(result)
    for item in db.query(CompanyWatch).filter_by(enabled=True).all():
        try:stats["Company: "+item.name]=await career_page(db,item)
        except Exception as e:stats["Company: "+item.name]="error: "+str(e)[:160]
    db.commit()
    stale_before=datetime.now(timezone.utc)-timedelta(days=60)
    db.query(Job).filter(Job.active.is_(True),Job.last_seen_at < stale_before,~Job.application.has()).update({Job.active:False},synchronize_session=False)
    db.commit()
    run.finished_at=datetime.now(timezone.utc);run.source_results=json.dumps(stats,ensure_ascii=False)
    run.total_new=sum(v for v in stats.values() if isinstance(v,int))
    run.total_indexed=db.query(Job).filter(Job.canonical_id.is_(None)).count();run.status="complete";db.commit()
    return {"sources":stats,"new":run.total_new,"total":run.total_indexed,"run_id":run.id}