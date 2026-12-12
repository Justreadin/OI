"""Evidence-aware opportunity classification and candidate-fit scoring."""
import re

from app.services.classification.ai_classifier import classify_ambiguous_opportunity
from app.services.classification.opportunity_taxonomy import OPPORTUNITY_TYPES

TRACKS = {
    "Product": ["product manager", "associate product", "technical product", "product owner", "product operations", "product analyst", "product management intern", "product internship"],
    "Growth": ["growth", "plg", "product-led", "lifecycle", "acquisition", "activation", "growth intern", "growth internship"],
    "GTM": ["go-to-market", "gtm", "product marketing", "demand generation", "outbound", "commercial"],
    "Strategy": ["strategy", "business operations", "business ops", "founder's associate", "chief of staff", "operations analyst"],
    "Venture Capital": ["venture capital", "vc analyst", "investment analyst", "venture fellow", "investment associate", "portfolio analyst", "due diligence"],
    "Research & Finance": ["research analyst", "investment research", "equity research", "financial analyst", "economic research", "market research", "research intern", "research internship", "investment intern"],
    "Policy & Government": ["policy analyst", "public policy", "government affairs", "public sector", "technology policy", "regulatory research", "policy intern", "policy internship"],
    "Development & Institutions": ["programme analyst", "program analyst", "development research", "think tank", "institutional strategy", "international development", "development intern", "programme intern"],
}
TRACKS_WITH_OTHER = (*TRACKS.keys(), "Other")

HARD_EXCLUDE = ["us citizens only", "us citizen only", "must be a us citizen", "u.s. citizens only", "must be a u.s. citizen", "security clearance required", "active security clearance required"]
JUNIOR = ["intern", "graduate", "junior", "associate", "entry level", "early career", "analyst", "fellow", "trainee"]
SENIOR = ["senior", "lead", "principal", "director", "head of", "10+ years", "8+ years", "7+ years"]


def classify_opportunity_type(title, description="", location=""):
    """Classify from explicit language. Analyst/junior roles are not internships."""
    title_text = re.sub(r"\s+", " ", str(title or "")).lower()
    text = title_text + " " + str(description or "").lower()
    patterns = [
        ("Internship", r"\b(intern(ship)?|interning|summer analyst intern)\b"),
        ("Fellowship", r"\b(fellow(ship)?)\b"),
        ("Graduate Programme", r"\b(graduate programme|graduate program|management trainee programme|management trainee program|graduate trainee)\b"),
        ("Research Opportunity", r"\b(research opportunity|research placement|research assistantship)\b"),
        ("Early-Career Programme", r"\b(early career programme|early career program|rotational programme|rotational program|new graduate programme|new graduate program)\b"),
        ("Part-Time Employment", r"\b(part[- ]time|working student)\b"),
        ("Full-Time Employment", r"\b(full[- ]time)\b"),
    ]
    for kind, pattern in patterns:
        if re.search(pattern, title_text):
            return kind
    # Description-only evidence must describe the opportunity itself, not mention internships in passing.
    if re.search(r"\b(apply for our internship|internship opportunity|internship position|this internship)\b", text):
        return "Internship"
    # For genuinely ambiguous programme/analyst listings, reuse the cached AI
    # interpretation already requested by score_job_detailed when available.
    if len(str(description or "")) >= 250 and re.search(r"\b(programme|program|analyst|associate|research|trainee)\b", text):
        interpreted = classify_ambiguous_opportunity(title, location, description)
        if interpreted and interpreted.get("confidence", 0) >= 0.75:
            return interpreted["opportunity_type"]
    return "Other"


def _evidence(text):
    patterns = [
        ("explicit_country_reference", r"[^.!?\n]*(?:applicants based in|candidates based in|open to applicants in|eligible in|must be based in|restricted to candidates in)\s+[A-Z][A-Za-z .'-]{1,60}[^.!?\n]*[.!?]?"),
        ("regional_reference", r"[^.!?\n]*(?:africa|europe|asia|north america|south america|oceania|middle east|latin america|sub-saharan africa)[^.!?\n]*[.!?]?"),
        ("worldwide", r"[^.!?\n]*(?:worldwide|work from anywhere|anywhere in the world|global remote)[^.!?\n]*[.!?]?"),
        ("country_restriction", r"[^.!?\n]*(?:must be based in|only applicants (?:located|based)|residents only|eligible to work in|authorized to work in|authorised to work in)[^.!?\n]*[.!?]?"),
        ("visa_sponsorship", r"[^.!?\n]*(?:visa sponsorship|sponsor(?:ship)? (?:is )?(?:available|provided)|work permit sponsorship)[^.!?\n]*[.!?]?"),
    ]
    found = []
    for kind, pattern in patterns:
        for match in re.finditer(pattern, text, re.I):
            quote = " ".join(match.group(0).split())[:350]
            if quote and quote not in [item["quote"] for item in found]:
                found.append({"type": kind, "quote": quote})
            if len(found) >= 8:
                return found
    return found


def _deterministic_track(title, location, description):
    title_text = str(title or "").lower()
    text = f"{title} {location} {description}".lower()
    title_counts = {track: sum(2 for term in terms if term in title_text) for track, terms in TRACKS.items()}
    full_counts = {track: sum(1 for term in terms if term in text) for track, terms in TRACKS.items()}
    counts = {track: title_counts[track] + full_counts[track] for track in TRACKS}
    ordered = sorted(counts.items(), key=lambda item: item[1], reverse=True)
    best_track, best_count = ordered[0]
    second_count = ordered[1][1] if len(ordered) > 1 else 0
    # A strong title match is decisive; low/no signal and close competing signals need interpretation.
    uncertain = best_count < 2 or (second_count > 0 and best_count - second_count <= 1)
    return best_track if best_count else "Other", counts, uncertain


def _country_aliases(value):
    raw=str(value or "").strip()
    if not raw: return set()
    aliases={re.sub(r"[^a-z0-9]+"," ",raw.casefold()).strip()}
    try:
        import pycountry
        country=pycountry.countries.lookup(raw)
        aliases.update({country.name.casefold(),country.alpha_2.casefold(),country.alpha_3.casefold()})
        aliases.add(country.name.casefold().replace("the ",""))
        if getattr(country,"official_name",None): aliases.add(country.official_name.casefold())
        if getattr(country,"common_name",None): aliases.add(country.common_name.casefold())
        aliases.update({"uk","u k","britain","great britain"} if country.alpha_2=="GB" else set())
        aliases.update({"us","u s","usa","u s a","america"} if country.alpha_2=="US" else set())
    except Exception:
        pass
    return {re.sub(r"[^a-z0-9]+"," ",x).strip() for x in aliases if x}

def _eligibility(text, location, preferences=None):
    """Estimate geography against candidate-declared residence/citizenship."""
    preferences=preferences or {}; lower=f"{location or ''} {text or ''}".lower()
    country=str(preferences.get("residence_country") or "").strip()
    citizenship=str(preferences.get("citizenship") or "").strip()
    citizenship_only=bool(re.search(r"\b(?:us|u\.s\.|united states) citizens? only\b|\bmust be (?:a )?(?:us|u\.s\.|united states) citizen\b",lower))
    if citizenship_only:
        citizen_aliases=_country_aliases(citizenship)
        if not citizen_aliases: return "verify"
        if not ("united states" in citizen_aliases or "us" in citizen_aliases or "usa" in citizen_aliases): return "restricted"
    normalized=re.sub(r"[^a-z0-9]+"," ",lower)
    country_aliases=_country_aliases(country)
    worldwide=bool(re.search(r"\b(worldwide|work from anywhere|anywhere in the world|global remote|open globally)\b",lower))
    if worldwide: return "likely"
    if country_aliases:
        country_match=any(re.search(r"\b"+re.escape(alias)+r"\b",normalized) for alias in country_aliases if len(alias)>1)
        acceptance=bool(re.search(r"\b(applicants|candidates|residents|based)\b.{0,100}\b(?:"+"|".join(re.escape(a) for a in country_aliases if len(a)>1)+r")\b",normalized))
        restriction_phrases=[]
        for match in re.finditer(r"(?:must be based in|must reside in|only applicants (?:located|based) in|residents only in|restricted to candidates in)\s+(?:the\s+)?([a-z][a-z .-]{1,60})",normalized):
            phrase=match.group(1).strip()
            phrase=re.split(r"\b(?:and|with|visa|sponsorship|who|where|unless|but)\b",phrase)[0].strip()
            restriction_phrases.append(phrase)
        for phrase in restriction_phrases:
            target_aliases=_country_aliases(phrase)
            if target_aliases and not (target_aliases & country_aliases): return "restricted"
            if target_aliases & country_aliases: return "likely"
        if acceptance or country_match: return "likely"
    # No country default: global users must declare their residence before OI
    # can make candidate-relative eligibility estimates.
    return "verify"


def score_job_detailed(title, location, description, preferences=None):
    preferences = preferences or {}
    title = str(title or "")
    location = str(location or "")
    description = str(description or "")
    text = f"{title} {location} {description}".lower()
    track, counts, uncertain = _deterministic_track(title, location, description)
    ai_result = classify_ambiguous_opportunity(title, location, description, preferences.get("residence_country", "")) if uncertain else None
    if ai_result and ai_result.get("confidence", 0) >= 0.65:
        track = ai_result["track"]
    if track not in TRACKS_WITH_OTHER:
        track = "Other"

    opportunity_type = classify_opportunity_type(title, description)
    if ai_result and ai_result.get("confidence", 0) >= 0.65 and opportunity_type == "Other":
        opportunity_type = ai_result["opportunity_type"]

    junior = any(term in text for term in JUNIOR)
    senior = any(term in title.lower() for term in SENIOR)
    remote = any(term in text for term in ["remote", "worldwide", "anywhere", "global", "distributed"])
    evidence = _evidence(text)
    eligibility = _eligibility(text, location, preferences)

    # Transparent fit score. This is a heuristic, not an AI-generated suitability verdict.
    role_signal = min(36, counts.get(track, 0) * 9)
    seniority_signal = 18 if junior else 3 if senior else 10
    work_mode_signal = 14 if remote else 0
    geography_signal = 14 if eligibility == "likely" else 3
    score = role_signal + seniority_signal + work_mode_signal + geography_signal
    selected_tracks = preferences.get("tracks")
    if isinstance(selected_tracks, (list, tuple, set)) and selected_tracks and track not in selected_tracks:
        score -= 18
    if eligibility in ("restricted", "ineligible"):
        score -= 50
    score = max(0, min(100, score))

    if ai_result:
        evidence.extend({"type": "ai_interpretation", "quote": quote} for quote in ai_result.get("evidence", []) if quote)
    evidence = evidence[:12]
    reasons = (
        f"Best-fit track: {track}. Opportunity type: {opportunity_type}. "
        f"Seniority signal: {'early-career' if junior else 'senior' if senior else 'unspecified'}. "
        f"Work mode: {'remote signal found' if remote else 'not clearly remote'}. "
        f"Geographic eligibility: {eligibility}. "
        f"{'AI-assisted interpretation used; confidence ' + str(round(ai_result['confidence'], 2)) + '. ' if ai_result else ''}"
        f"Candidate residence country: {preferences.get('residence_country') or 'not provided'}. "
        "Remote or regional wording alone does not confirm eligibility. Verify the employer's country, work-authorisation, tax and location policy before applying."
    )
    return score, track, eligibility, reasons, evidence


def score_job(title, location, description, preferences=None):
    """Backward-compatible four-value scoring API."""
    score, track, eligibility, reasons, _ = score_job_detailed(title, location, description, preferences)
    return score, track, eligibility, reasons


def explain_score_components(title, location, description, preferences=None, eligibility_override=None):
    """Return the deterministic components behind the discovery heuristic.

    These are transparent ranking signals, not calibrated probabilities or hiring
    predictions. Keep this function aligned with score_job_detailed.
    """
    preferences=preferences or {}
    _, track, eligibility, rationale, evidence = score_job_detailed(title,location,description,preferences)
    if eligibility_override in {"likely","restricted","verify"}: eligibility=eligibility_override
    title_text=str(title or "").lower(); text=f"{title} {location} {description}".lower()
    _, counts, _ = _deterministic_track(title,location,description)
    role=min(36,counts.get(track,0)*9)
    junior=any(term in text for term in JUNIOR)
    senior=any(term in title_text for term in SENIOR)
    seniority=18 if junior else 3 if senior else 10
    remote=any(term in text for term in ["remote","worldwide","anywhere","global","distributed"])
    work_mode=14 if remote else 0
    geography=14 if eligibility=="likely" else 3
    track_penalty=18 if isinstance(preferences.get("tracks"),(list,tuple,set)) and preferences.get("tracks") and track not in preferences.get("tracks") else 0
    eligibility_penalty=50 if eligibility in ("restricted","ineligible") else 0
    raw=role+seniority+work_mode+geography-track_penalty-eligibility_penalty
    final_score=max(0,min(100,raw))
    clamp_adjustment=final_score-raw
    components=[
        {"name":"role_alignment_signal","points":role,"maximum":36,"basis":f"{counts.get(track,0)} deterministic title/description matches for {track}"},
        {"name":"seniority_signal","points":seniority,"maximum":18,"basis":"Early-career language found" if junior else "Senior language found" if senior else "Seniority not clearly specified"},
        {"name":"work_mode_signal","points":work_mode,"maximum":14,"basis":"Remote/distributed wording found" if remote else "No clear remote signal found"},
        {"name":"geography_signal","points":geography,"maximum":14,"basis":f"Candidate-relative geography assessment: {eligibility}"},
        {"name":"track_preference_adjustment","points":-track_penalty,"maximum":0,"basis":"Role track is outside declared candidate preferences" if track_penalty else "No track preference penalty"},
        {"name":"eligibility_adjustment","points":-eligibility_penalty,"maximum":0,"basis":"Explicit restriction conflicts with candidate context" if eligibility_penalty else "No explicit restriction penalty"},
        {"name":"score_floor_ceiling_adjustment","points":clamp_adjustment,"maximum":0,"basis":"Applied the documented 0–100 score boundary" if clamp_adjustment else "No boundary adjustment"}
    ]
    return {"score":final_score,"scale":"heuristic_0_100_not_probability","components":components,"eligibility":eligibility,"track":track,"evidence_quotes":evidence,"rationale":rationale,"limitations":["The score is a deterministic heuristic, not a probability of interview or hiring.","Remote wording does not establish worldwide eligibility.","Missing candidate or employer information produces uncertainty, not inferred permission.","The score does not assess the full quality of a candidate's work or the employer's selection process."]}
