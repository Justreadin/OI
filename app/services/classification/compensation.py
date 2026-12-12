"""Rules-based Compensation Intelligence. No market estimates or FX rates are invented."""
import re
from typing import Any

CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "₦": "NGN"}
CURRENCY_CODES = ("USD", "EUR", "GBP", "NGN", "CAD", "AUD", "CHF", "INR", "ZAR")

def _amount(value: str) -> float:
    return float(value.replace(",", "").replace(" ", ""))

def extract_advertised_compensation(text: str) -> dict[str, Any]:
    """Extract an explicit salary range or single amount; preserve uncertainty."""
    source = re.sub(r"\s+", " ", text or "")
    currency = None
    for symbol, code in CURRENCY_SYMBOLS.items():
        if symbol in source:
            currency = code
            break
    if not currency:
        match = re.search(r"\b(" + "|".join(CURRENCY_CODES) + r")\b", source, re.I)
        if match:
            currency = match.group(1).upper()
    # Only parse amounts close to salary/compensation language to avoid arbitrary numbers.
    match = re.search(r"(?:salary|compensation|pay|\bper year\b|\bannually\b|\bannual\b)[^\n]{0,100}?([€$£₦]?\s*\d[\d,]*(?:\.\d+)?\s*[kK]?)\s*(?:-|–|—|to)\s*([€$£₦]?\s*\d[\d,]*(?:\.\d+)?\s*[kK]?)", source, re.I)
    if not match:
        match = re.search(r"([€$£₦]\s*\d[\d,]*(?:\.\d+)?\s*[kK]?)\s*(?:-|–|—|to)\s*([€$£₦]?\s*\d[\d,]*(?:\.\d+)?\s*[kK]?)", source, re.I)
    if not match:
        return {"status": "undisclosed", "label": "Undisclosed", "currency": currency, "minimum": None, "maximum": None, "period": None, "source": "No explicit salary range confidently extracted"}
    def parse(raw: str) -> float:
        raw = raw.strip().replace("€", "").replace("$", "").replace("£", "").replace("₦", "").replace(",", "").strip()
        mult = 1000 if raw.lower().endswith("k") else 1
        return float(raw[:-1] if mult == 1000 else raw) * mult
    lo, hi = parse(match.group(1)), parse(match.group(2))
    if hi < lo:
        lo, hi = hi, lo
    period = "annual" if re.search(r"annual|annually|per year|\/year|yearly", source, re.I) else "unspecified"
    return {"status": "advertised", "label": match.group(0).strip(), "currency": currency, "minimum": lo, "maximum": hi, "period": period, "source": "Explicit compensation text in opportunity listing"}

def assess_compensation(description: str, preferences: dict) -> dict[str, Any]:
    advertised = extract_advertised_compensation(description)
    result = {"advertised": advertised, "score": None, "classification": "Insufficient Data", "confidence": "Low", "explanation": [], "market_position": "Not assessed", "market_range": None}
    if advertised["status"] != "advertised":
        result["explanation"].append("The listing does not contain a reliably extractable advertised salary range. No score has been generated.")
        return result
    if not advertised["currency"]:
        result["explanation"].append("A salary range was detected, but its currency is unclear. It cannot be compared with candidate preferences yet.")
        return result
    pref_currency = (preferences.get("compensation_currency") or "USD").upper()
    if advertised["currency"] != pref_currency:
        result["explanation"].append(f"Advertised currency is {advertised['currency']}; candidate preference currency is {pref_currency}. No exchange rate is configured, so currencies are not compared or silently converted.")
        return result
    minimum = preferences.get("compensation_minimum")
    target = preferences.get("compensation_target")
    if minimum in (None, "") and target in (None, ""):
        result["explanation"].append("Add a minimum or target compensation preference in Search Rules to calculate personal compensation fit.")
        return result
    try:
        minimum = float(minimum) if minimum not in (None, "") else 0.0
        target = float(target) if target not in (None, "") else minimum
    except (TypeError, ValueError):
        result["explanation"].append("Candidate compensation preferences are incomplete or invalid.")
        return result
    low, high = advertised["minimum"], advertised["maximum"]
    if high < minimum:
        score = 20
        result["explanation"].append("The top of the advertised range is below the candidate's minimum.")
    elif low >= max(target, minimum):
        score = 95
        result["explanation"].append("The entire advertised range meets or exceeds the candidate's target.")
    elif high >= target and low < target:
        score = 80
        result["explanation"].append("The advertised range reaches the candidate's target, but the lower end does not.")
    elif high >= minimum:
        score = 60
        result["explanation"].append("The advertised range overlaps the candidate's minimum but does not reach the target.")
    else:
        score = 35
        result["explanation"].append("The advertised range is below the candidate's stated expectations.")
    result.update({"score": score, "classification": "Excellent Fit" if score >= 85 else "Good Fit" if score >= 70 else "Moderate Fit" if score >= 50 else "Poor Fit", "confidence": "Medium", "market_position": "Not assessed — no market benchmark connected"})
    if advertised["period"] == "unspecified":
        result["explanation"].append("The listing's pay frequency is not explicit; confirm whether the range is annual, monthly or another period before comparing definitively.")
        result["confidence"] = "Low"
    result["explanation"].append("This is a preference-overlap assessment, not a market salary benchmark or a guarantee of negotiability.")
    return result
