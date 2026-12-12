"""Explicit candidate-region preferences and safe regional defaults.

No precise location, citizenship, work-authorisation or pricing region is inferred
from IP address. These values are candidate-declared and editable.
"""
from __future__ import annotations
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import re

REGION_BY_COUNTRY = {
    **{c:"africa" for c in "DZ AO BJ BW BF BI CV CM CF TD KM CG CD CI DJ EG GQ ER SZ ET GA GM GH GN GW KE LS LR LY MG MW ML MR MU MA MZ NA NE NG RW ST SN SC SL SO ZA SS SD TZ TG TN UG ZM ZW".split()},
    **{c:"europe" for c in "AL AD AT BY BE BA BG HR CY CZ DK EE FI FR DE GR HU IS IE IT XK LV LI LT LU MT MD MC ME NL MK NO PL PT RO RU SM RS SK SI ES SE CH UA GB VA".split()},
    **{c:"asia_pacific" for c in "AF AM AZ BH BD BT BN KH CN GE HK IN ID IR IQ IL JP JO KZ KW KG LA LB MO MY MV MN MM NP KP PK PS PH QA SA SG KR LK SY TW TJ TH TL TR TM AE UZ VN YE AU FJ KI MH FM NR NZ PW PG WS SB TO TV VU".split()},
    **{c:"americas" for c in "AG AR BS BB BZ BO BR CA CL CO CR CU DM DO EC SV GD GT GY HT HN JM MX NI PA PY PE KN LC VC SR TT US UY VE".split()},
}

def country(value: str) -> str:
    raw=(value or "").strip()
    if not raw: raise ValueError("Country is required.")
    try:
        import pycountry
        item=pycountry.countries.get(alpha_2=raw.upper()) if re.fullmatch(r"[A-Za-z]{2}",raw) else pycountry.countries.lookup(raw)
        if not item: raise ValueError
        return item.alpha_2
    except ImportError:
        code=raw.upper()
        if code not in REGION_BY_COUNTRY: raise ValueError("Unknown ISO country code or country name.")
        return code
    except Exception as exc: raise ValueError("Unknown ISO country code or country name.") from exc

def currency(value: str) -> str:
    code=(value or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{3}",code): raise ValueError("Use a three-letter ISO 4217 currency code.")
    try:
        import pycountry
        if not pycountry.currencies.get(alpha_3=code): raise ValueError
    except ImportError:
        if code not in {"USD","EUR","GBP","NGN","CAD","AUD","INR","ZAR","JPY","SGD","CHF","KES","GHS","AED","BRL","MXN"}: raise ValueError("Unknown currency code.")
    except Exception as exc: raise ValueError("Unknown currency code.") from exc
    return code

def timezone_name(value: str) -> str:
    value=(value or "").strip()
    if not value: return ""
    try: ZoneInfo(value)
    except ZoneInfoNotFoundError as exc: raise ValueError("Use a valid IANA time-zone name.") from exc
    return value

def normalize_region_preferences(payload: dict) -> dict:
    allowed={"residence_country","citizenship_country","work_authorisation_mode","authorised_countries","preferred_countries","relocation_countries","relocation_willingness","sponsorship_required","preferred_currency","timezone","locale","language","date_format","phone_country_code","compensation_period","regional_discovery_enabled"}
    p={k:v for k,v in payload.items() if k in allowed}
    for key in ("residence_country","citizenship_country","phone_country_code"):
        if p.get(key): p[key]=country(str(p[key]))
    for key in ("authorised_countries","preferred_countries","relocation_countries"):
        values=p.get(key,[])
        if not isinstance(values,list) or len(values)>80: raise ValueError(f"{key} must be a list of up to 80 country codes.")
        p[key]=sorted({country(str(v)) for v in values})
    enums={"work_authorisation_mode":{"unknown","any","residence_country","selected_countries","citizen_or_permanent_resident","authorised_without_sponsorship","sponsorship_required","other"},"relocation_willingness":{"yes","no","case_by_case"},"date_format":{"YYYY-MM-DD","DD/MM/YYYY","MM/DD/YYYY"},"compensation_period":{"hour","day","week","month","year"}}
    for key,choices in enums.items():
        if key in p and p[key] not in choices: raise ValueError(f"Unsupported {key}.")
    if p.get("preferred_currency"): p["preferred_currency"]=currency(p["preferred_currency"])
    if p.get("timezone"): p["timezone"]=timezone_name(p["timezone"])
    for key,maxlen in (("locale",35),("language",35)):
        if key in p and (not isinstance(p[key],str) or len(p[key])>maxlen): raise ValueError(f"Invalid {key}.")
    if "sponsorship_required" in p and not isinstance(p["sponsorship_required"],bool): raise ValueError("sponsorship_required must be boolean.")
    if "regional_discovery_enabled" in p and not isinstance(p["regional_discovery_enabled"],bool): raise ValueError("regional_discovery_enabled must be boolean.")
    return p

def regional_defaults(country_code: str) -> dict:
    code=country(country_code)
    return {"country_code":code,"region":REGION_BY_COUNTRY.get(code,"global"),"pricing_enabled":False,"pricing_policy":"not_configured","currency":"","tax_policy":"not_configured","legal_review_required":True}
