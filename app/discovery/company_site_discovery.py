
"""Bounded extraction of public company career pages and vacancy metadata.

This module discovers career links, sitemap declarations, ATS fingerprints
and explicitly published Schema.org JobPosting records.

It does not independently verify employers or persist opportunities.
"""

from __future__ import annotations

import json
import re
import urllib.parse

from bs4 import BeautifulSoup

from app.discovery.source_operations import (
    canonical_domain,
    detect_ats,
)


CAREER_TERMS = re.compile(
    r"career|jobs?|vacanc|opportunit|join[- ]?us|"
    r"work[- ]?with[- ]?us|talent",
    re.IGNORECASE,
)

SITEMAP_TERMS = re.compile(
    r"sitemap(?:[-_][a-z0-9_-]+)?\.xml",
    re.IGNORECASE,
)

MAX_LINKS = 12
MAX_SITEMAPS = 10
MAX_JOB_POSTINGS = 100
MAX_HTML_BYTES = 2_000_000


def _json_objects(value):
    """Yield JSON-LD objects, including objects nested in @graph."""
    if isinstance(value, dict):
        yield value

        graph = value.get("@graph")

        if isinstance(graph, (dict, list)):
            yield from _json_objects(graph)

    elif isinstance(value, list):
        for item in value:
            yield from _json_objects(item)


def _jobposting(node):
    """Identify Schema.org JobPosting objects."""
    kind = node.get("@type") or []

    if isinstance(kind, str):
        kind = [kind]

    return any(
        str(item).lower().endswith("jobposting")
        for item in kind
    )


def _absolute_https_url(value, base_url):
    """Resolve a URL and accept only absolute HTTPS destinations."""
    if not value:
        return None

    try:
        absolute = urllib.parse.urljoin(base_url, str(value).strip())
        parsed = urllib.parse.urlparse(absolute)

        if parsed.scheme.lower() != "https" or not parsed.hostname:
            return None

        return absolute

    except (TypeError, ValueError):
        return None


def _extract_location(node):
    """Extract readable job-location information from JSON-LD."""
    locations = node.get("jobLocation") or []

    if isinstance(locations, dict):
        locations = [locations]

    if not isinstance(locations, list):
        return []

    extracted = []

    for item in locations[:20]:
        if not isinstance(item, dict):
            continue

        address = item.get("address") or {}

        if isinstance(address, str):
            value = address.strip()

        elif isinstance(address, dict):
            parts = [
                str(address.get(key)).strip()
                for key in (
                    "streetAddress",
                    "addressLocality",
                    "addressRegion",
                    "postalCode",
                    "addressCountry",
                )
                if address.get(key)
            ]

            value = ", ".join(parts)

        else:
            value = ""

        if value and value not in extracted:
            extracted.append(value)

    return extracted


def _extract_sitemap_links(soup, base_url):
    """Find explicitly declared same-host HTTPS sitemap URLs."""
    base = urllib.parse.urlparse(base_url)
    sitemap_urls = []

    def add(candidate):
        absolute = _absolute_https_url(candidate, base_url)

        if not absolute:
            return

        parsed = urllib.parse.urlparse(absolute)

        if parsed.hostname != base.hostname:
            return

        if absolute not in sitemap_urls:
            sitemap_urls.append(absolute)

    # Standard sitemap declarations in HTML link elements.
    for link in soup.find_all("link", href=True):
        rel = link.get("rel") or []

        if isinstance(rel, str):
            rel = rel.split()

        if any(str(item).lower() == "sitemap" for item in rel):
            add(link["href"])

    # Some websites expose sitemap links as ordinary anchors.
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        absolute = _absolute_https_url(href, base_url)

        if not absolute:
            continue

        parsed = urllib.parse.urlparse(absolute)

        if parsed.hostname != base.hostname:
            continue

        if SITEMAP_TERMS.search(parsed.path):
            add(absolute)

        if len(sitemap_urls) >= MAX_SITEMAPS:
            break

    return sitemap_urls[:MAX_SITEMAPS]


def parse_company_page(html: str, base_url: str) -> dict:
    """Extract bounded career-page and vacancy evidence from company HTML."""
    soup = BeautifulSoup(
        str(html)[:MAX_HTML_BYTES],
        "html.parser",
    )

    base = urllib.parse.urlparse(base_url)

    if base.scheme.lower() != "https" or not base.hostname:
        raise ValueError("Company page must have a valid HTTPS URL.")

    title = (
        soup.title.get_text(" ", strip=True)
        if soup.title
        else ""
    )[:300]

    description = ""
    meta = soup.find(
        "meta",
        attrs={"name": re.compile(r"^description$", re.IGNORECASE)},
    )

    if meta:
        description = str(meta.get("content") or "")[:1000]

    career_links = []
    ats_links = []

    for anchor in soup.find_all("a", href=True):
        absolute = _absolute_https_url(anchor["href"], base_url)

        if not absolute:
            continue

        parsed = urllib.parse.urlparse(absolute)

        label = " ".join(
            [
                anchor.get_text(" ", strip=True),
                parsed.path,
            ]
        )

        # Career navigation must remain on the company's original host.
        if parsed.hostname == base.hostname:
            if (
                CAREER_TERMS.search(label)
                and absolute not in career_links
            ):
                career_links.append(absolute)

        # External links are retained as ATS fingerprint candidates.
        elif absolute not in ats_links:
            ats_links.append(absolute)

        if len(career_links) >= MAX_LINKS:
            break

    sitemap_urls = _extract_sitemap_links(
        soup,
        base_url,
    )

    job_postings = []
    seen_job_urls = set()

    for script in soup.find_all(
        "script",
        attrs={"type": re.compile(r"^application/ld\+json$", re.I)},
    ):
        raw = script.string or script.get_text()

        if not raw:
            continue

        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, TypeError, ValueError):
            continue

        for node in _json_objects(data):
            if not _jobposting(node):
                continue

            raw_url = (
                node.get("url")
                or node.get("@id")
                or ""
            )

            job_url = _absolute_https_url(
                raw_url,
                base_url,
            ) if raw_url else ""

            # Do not invent a vacancy URL when the source omitted it.
            if job_url and job_url in seen_job_urls:
                continue

            if job_url:
                seen_job_urls.add(job_url)

            organization = node.get("hiringOrganization") or {}

            if isinstance(organization, dict):
                company = (
                    organization.get("name")
                    or ""
                )
            elif isinstance(organization, str):
                company = organization
            else:
                company = ""

            employment_type = node.get("employmentType")

            if isinstance(employment_type, list):
                employment_type = ", ".join(
                    str(item) for item in employment_type
                )

            posting = {
                "title": str(
                    node.get("title")
                    or node.get("name")
                    or ""
                )[:300],
                "company": str(company)[:240],
                "url": job_url,
                "description": str(
                    node.get("description") or ""
                )[:40000],
                "employment_type": employment_type,
                "date_posted": node.get("datePosted"),
                "valid_through": node.get("validThrough"),
                "locations": _extract_location(node),
                "source": "company_site_jsonld_jobposting",
                "structured_data": True,
            }

            # A JobPosting without a title is not a usable vacancy record.
            if not posting["title"]:
                continue

            job_postings.append(posting)

            if len(job_postings) >= MAX_JOB_POSTINGS:
                break

        if len(job_postings) >= MAX_JOB_POSTINGS:
            break

    ats_candidates = [
        detect_ats(link)
        for link in ats_links
    ]

    ats = next(
        (
            item
            for item in ats_candidates
            if item.get("provider") != "unknown"
        ),
        {
            "provider": "unknown",
            "confidence": "none",
            "evidence": "no_known_domain_signature",
        },
    )

    return {
        "page_title": title,
        "description": description,
        "canonical_domain": canonical_domain(base_url),
        "career_links": career_links,
        "sitemap_urls": sitemap_urls,
        "ats_detection": ats,
        "job_postings": job_postings,
        "extraction_method": (
            "same_site_links_sitemap_and_"
            "schema_org_jobposting_v2"
        ),
    }


def parse_sitemap_xml(
    xml_text: str,
    base_url: str,
    limit: int = 200,
) -> dict:
    """Extract bounded same-host career URLs and nested sitemap locations."""
    import xml.etree.ElementTree as ET

    base = urllib.parse.urlparse(base_url)

    if base.scheme.lower() != "https" or not base.hostname:
        raise ValueError("Sitemap must have a valid HTTPS base URL.")

    try:
        root = ET.fromstring(str(xml_text)[:1_000_000])
    except ET.ParseError:
        return {
            "urls": [],
            "nested_sitemaps": [],
        }

    urls = []
    nested_sitemaps = []

    for node in list(root)[:max(limit, 1)]:
        tag = node.tag.rsplit("}", 1)[-1].lower()

        loc = next(
            (
                child.text.strip()
                for child in list(node)
                if (
                    child.tag.rsplit("}", 1)[-1].lower() == "loc"
                    and child.text
                )
            ),
            "",
        )

        if not loc:
            continue

        absolute = _absolute_https_url(
            loc,
            base_url,
        )

        if not absolute:
            continue

        parsed = urllib.parse.urlparse(absolute)

        if parsed.hostname != base.hostname:
            continue

        if tag == "sitemap":
            if (
                absolute not in nested_sitemaps
                and len(nested_sitemaps) < 5
            ):
                nested_sitemaps.append(absolute)

        elif tag == "url":
            if (
                CAREER_TERMS.search(absolute)
                or re.search(
                    r"/(?:job|position|vacanc|opening)(?:/|-|$)",
                    parsed.path,
                    re.IGNORECASE,
                )
            ):
                if absolute not in urls:
                    urls.append(absolute)

        if len(urls) >= limit:
            break

    return {
        "urls": urls[:limit],
        "nested_sitemaps": nested_sitemaps[:5],
    }
