"""Curated global opportunity-source registry.

Registry entries are discovery targets, not claims of live integration or guaranteed
vacancy coverage. `integration_status` is deliberately explicit.
"""
from __future__ import annotations

REGIONS = {
    "africa": [
        ("NG", "Jobberman", "https://www.jobberman.com/", "commercial_board"),
        ("GH", "Jobberman Ghana", "https://www.jobberman.com.gh/", "commercial_board"),
        ("KE", "BrighterMonday Kenya", "https://www.brightermonday.co.ke/", "commercial_board"),
        ("UG", "BrighterMonday Uganda", "https://www.brightermonday.co.ug/", "commercial_board"),
        ("TZ", "ZoomTanzania Jobs", "https://www.zoomtanzania.com/", "commercial_board"),
        ("ZA", "CareerJunction", "https://www.careerjunction.co.za/", "commercial_board"),
        ("ZA", "Careers24", "https://www.careers24.com/", "commercial_board"),
        ("EG", "Wuzzuf", "https://wuzzuf.net/", "commercial_board"),
        ("MA", "Emploi.ma", "https://www.emploi.ma/", "commercial_board"),
        ("NG", "MyJobMag Nigeria", "https://www.myjobmag.com/", "commercial_board"),
        ("NG", "Federal Ministry of Labour and Employment", "https://labour.gov.ng/", "government_portal"),
        ("ZA", "South African Government Jobs", "https://www.gov.za/about-government/government-jobs", "government_portal"),
        ("KE", "Kenya Public Service Commission", "https://www.publicservice.go.ke/", "government_portal"),
        ("GH", "Ghana Public Services Commission", "https://psc.gov.gh/", "government_portal"),
        ("INT", "African Development Bank Careers", "https://www.afdb.org/en/about-us/careers", "international_organization"),
        ("INT", "African Union Careers", "https://careers.au.int/", "international_organization"),
    ],
    "europe": [
        ("EU", "EURES", "https://eures.europa.eu/", "public_employment_network"),
        ("DE", "Federal Employment Agency Job Search", "https://www.arbeitsagentur.de/jobsuche/", "government_portal"),
        ("FR", "France Travail", "https://www.francetravail.fr/", "government_portal"),
        ("GB", "Find a Job", "https://www.gov.uk/find-a-job", "government_portal"),
        ("NL", "Werk.nl", "https://www.werk.nl/", "government_portal"),
        ("NO", "Arbeidsplassen", "https://arbeidsplassen.nav.no/", "government_portal"),
        ("SE", "Arbetsförmedlingen Platsbanken", "https://arbetsformedlingen.se/platsbanken/", "government_portal"),
        ("IE", "JobsIreland", "https://jobsireland.ie/", "government_portal"),
        ("ES", "Empléate", "https://empleate.gob.es/", "government_portal"),
        ("CH", "Job-Room", "https://www.job-room.ch/", "government_portal"),
        ("EU", "EuroBrussels", "https://www.eurobrussels.com/", "specialist_board"),
        ("EU", "EURAXESS", "https://euraxess.ec.europa.eu/jobs", "research_board"),
    ],
    "asia_pacific": [
        ("IN", "National Career Service India", "https://www.ncs.gov.in/", "government_portal"),
        ("IN", "Naukri", "https://www.naukri.com/", "commercial_board"),
        ("SG", "MyCareersFuture", "https://www.mycareersfuture.gov.sg/", "government_portal"),
        ("SG", "JobStreet Singapore", "https://www.jobstreet.com.sg/", "commercial_board"),
        ("AU", "Workforce Australia", "https://www.workforceaustralia.gov.au/", "government_portal"),
        ("AU", "SEEK Australia", "https://www.seek.com.au/", "commercial_board"),
        ("NZ", "New Zealand Government Jobs", "https://jobs.govt.nz/", "government_portal"),
        ("NZ", "Trade Me Jobs", "https://www.trademe.co.nz/a/jobs", "commercial_board"),
        ("JP", "Hello Work Internet Service", "https://www.hellowork.mhlw.go.jp/", "government_portal"),
        ("PH", "PhilJobNet", "https://philjobnet.gov.ph/", "government_portal"),
        ("MY", "MYFutureJobs", "https://www.myfuturejobs.gov.my/", "government_portal"),
        ("ID", "Karirhub", "https://karirhub.kemnaker.go.id/", "government_portal"),
        ("KR", "Work24", "https://www.work24.go.kr/", "government_portal"),
        ("TH", "Thai Government Employment Service", "https://www.doe.go.th/", "government_portal"),
    ],
    "middle_east": [
        ("AE", "Bayt", "https://www.bayt.com/", "commercial_board"),
        ("AE", "GulfTalent", "https://www.gulftalent.com/", "commercial_board"),
        ("SA", "Jadarat", "https://jadarat.sa/", "government_portal"),
        ("SA", "Saudi Ministry of Human Resources", "https://www.hrsd.gov.sa/", "government_portal"),
        ("QA", "Qatar Living Jobs", "https://www.qatarliving.com/jobs", "commercial_board"),
        ("BH", "Bahrain National Employment Platform", "https://www.mol.gov.bh/", "government_portal"),
        ("JO", "Jordan Ministry of Labour", "https://mol.gov.jo/", "government_portal"),
    ],
    "americas": [
        ("US", "USAJOBS", "https://www.usajobs.gov/", "government_api"),
        ("CA", "Job Bank Canada", "https://www.jobbank.gc.ca/", "government_portal"),
        ("MX", "Servicio Nacional de Empleo", "https://www.empleo.gob.mx/", "government_portal"),
        ("BR", "Emprega Brasil", "https://empregabrasil.mte.gov.br/", "government_portal"),
        ("AR", "Portal Empleo Argentina", "https://www.portalempleo.gob.ar/", "government_portal"),
        ("CL", "Bolsa Nacional de Empleo Chile", "https://www.bne.cl/", "government_portal"),
        ("CO", "Servicio Público de Empleo Colombia", "https://www.serviciodeempleo.gov.co/", "government_portal"),
        ("PE", "Empleos Perú", "https://www.empleosperu.gob.pe/", "government_portal"),
    ],
    "global": [
        ("INT", "UN Careers", "https://careers.un.org/", "international_organization"),
        ("INT", "ILO Jobs", "https://jobs.ilo.org/", "international_organization"),
        ("INT", "World Bank Careers", "https://www.worldbank.org/ext/en/careers", "international_organization"),
        ("INT", "UNICEF Careers", "https://jobs.unicef.org/", "international_organization"),
        ("INT", "WHO Careers", "https://www.who.int/careers", "international_organization"),
        ("INT", "UNDP Jobs", "https://jobs.undp.org/", "international_organization"),
        ("INT", "UN Volunteers", "https://www.unv.org/", "volunteer_and_early_career"),
        ("INT", "European Space Agency Careers", "https://www.esa.int/About_Us/Careers_at_ESA", "international_organization"),
        ("INT", "Asian Development Bank Careers", "https://www.adb.org/work-with-us/careers", "international_organization"),
        ("INT", "International Finance Corporation Careers", "https://www.ifc.org/en/about/careers", "international_organization"),
    ],
}


def source_catalog():
    rows=[]
    for region, entries in REGIONS.items():
        for country, name, url, kind in entries:
            rows.append({"region":region,"country_code":country,"name":name,"url":url,"source_type":kind,
                         "integration_status":"catalogued_not_integrated","verification":"official_or_primary_source_link_reviewed",
                         "coverage_claim":"source_exists; live vacancy coverage not yet measured"})
    return rows

# Operational classification. A catalogued portal is still a usable source link,
# but it is not represented as an automated feed unless a supported adapter exists.
LIVE_ATS_ADAPTERS = {
    "Greenhouse": "employer_board_slug",
    "Lever": "employer_board_slug",
    "Ashby": "employer_board_slug",
    "SmartRecruiters": "employer_company_slug",
    "Recruitee": "employer_subdomain",
    "Workable": "employer_account_slug",
    "Personio": "employer_account_slug_xml_feed_must_be_enabled",
    "Workday": "tenant_site_host_configuration",
    "BambooHR": "employer_subdomain",
    "Breezy HR": "employer_board_slug",
    "Teamtailor": "public_rss_feed_url",
    "Rippling": "employer_board_slug",
}


def operational_source_catalog():
    rows=source_catalog()
    ats_urls={
        "Greenhouse":"https://docs.greenhouse.io/job-board",
        "Lever":"https://github.com/lever/postings-api",
        "Ashby":"https://developers.ashbyhq.com/docs/public-job-posting-api",
        "SmartRecruiters":"https://developers.smartrecruiters.com/",
        "Recruitee":"https://docs.recruitee.com/",
        "Workable":"https://workable.readme.io/",
        "Personio":"https://developer.personio.de/",
        "Workday":"https://developer.workday.com/",
        "BambooHR":"https://documentation.bamboohr.com/",
        "Breezy HR":"https://breezy.hr/",
        "Teamtailor":"https://docs.teamtailor.com/",
        "Rippling":"https://ats.rippling.com/",
    }
    for name,url in ats_urls.items():
        rows.append({"region":"global","country_code":"INT","name":name,"url":url,"source_type":"applicant_tracking_system","verification":"vendor_documentation_or_public_careers_feed_reviewed","coverage_claim":"employer-board scoped; not a global index"})
    for row in rows:
        name=row["name"]
        if name in LIVE_ATS_ADAPTERS:
            row.update(integration_status="adapter_available_configuration_required",
                       integration_mode=LIVE_ATS_ADAPTERS[name],
                       operational_note="Collector implemented; requires an employer board identifier or feed URL.")
        elif name == "USAJOBS":
            row.update(integration_status="official_api_credentials_required",
                       integration_mode="official_api_key",
                       operational_note="Official API collector implemented; requires approved API key and user-agent/contact value.")
        else:
            row.update(integration_status="official_source_link_available",
                       integration_mode="external_source_or_partner_feed",
                       operational_note="Available as a verified source destination. Automated ingestion requires an official API/feed, permission, or partner agreement.")
    return rows
