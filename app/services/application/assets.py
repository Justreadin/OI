"""Role-aware candidate links; values are supplied by the authenticated user's profile."""
from app.services.candidate.profile import PROFILE
ASSETS=[
 {"key":"portfolio_website","label":"Portfolio website","url":PROFILE["links"]["portfolio"],"type":"portfolio","tracks":["all"],"description":"Candidate-provided portfolio website."},
 {"key":"portfolio_pdf","label":"Portfolio document","url":PROFILE["links"]["portfolio_pdf"],"type":"document","tracks":["all"],"description":"Candidate-provided supporting portfolio."},
 {"key":"github","label":"Code repository","url":PROFILE["links"]["github"],"type":"technical","tracks":["Engineering","Product","Data"],"description":"Candidate-provided technical work."},
 {"key":"research","label":"Research publication","url":PROFILE["links"]["research"],"type":"research","tracks":["Research & Finance","Policy & Institutions","Strategy"],"description":"Candidate-provided research work."},
 {"key":"email","label":"Email","url":"mailto:"+PROFILE["contact"]["email"],"type":"contact","tracks":["all"],"description":"Candidate's verified contact address."}
]
def select_assets(track:str,title:str="",description:str=""):
 text=f"{track} {title} {description}".lower()
 return [a.copy() for a in ASSETS if "all" in a["tracks"] or any(t.lower() in text for t in a["tracks"])]
