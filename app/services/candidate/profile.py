"""Blank candidate profile schema; no founder identity or geography is bundled."""
PROFILE = {
    "name": "", "headline": "", "location": "",
    "contact": {"email": "", "phone": ""},
    "education": [], "experience": [], "evidence": [{"id":"candidate_evidence","name":"Candidate-provided evidence","role":"","tracks":[],"facts":[]}],
    "work_preferences": {"countries": [], "remote_regions": [], "must_explicitly_accept_residence_country": True, "exclude_roles_requiring_unavailable_work_authorisation": True},
    "tracks": {
        "Product": ["Product Manager", "Product Analyst", "Product Operations"],
        "Engineering": ["Software Engineer", "Platform Engineer", "Data Engineer"],
        "Design": ["Product Designer", "UX Designer", "Researcher"],
        "Growth": ["Growth Manager", "Lifecycle", "Acquisition"],
        "Strategy": ["Strategy Analyst", "Business Operations"],
        "Research & Finance": ["Research Analyst", "Investment Analyst", "Financial Analyst"],
        "Policy & Institutions": ["Policy Analyst", "Programme Analyst", "Institutional Research"]
    },
    "links": {"portfolio": "", "portfolio_pdf": "", "github": "", "linkedin": "", "research": "", "resume_source": "", "payla": ""},
    "location_policy": "Evaluate eligibility against the candidate's declared residence, citizenship and work authorisation. Do not infer eligibility from region or remote status alone."
}
