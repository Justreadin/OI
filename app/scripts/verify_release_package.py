"""Fail release packaging if databases, secrets, user data or browser state ship."""
from __future__ import annotations
import sys, zipfile, re
from pathlib import PurePosixPath

FORBIDDEN_SUFFIXES={".db",".sqlite",".sqlite3",".wal",".shm",".pem",".p12",".pfx"}
FORBIDDEN_PARTS={"browser_sessions","browser_profiles","uploads","user_uploads",".git"}
SECRET_NAMES={"service-account.json","firebase-adminsdk.json","credentials.json",".env",".env.production"}

def audit(path):
    findings=[]
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            p=PurePosixPath(name); lower=name.lower()
            if p.suffix.lower() in FORBIDDEN_SUFFIXES: findings.append((name,"forbidden file suffix"))
            if any(part.lower() in FORBIDDEN_PARTS for part in p.parts): findings.append((name,"private runtime/user-state directory"))
            if p.name.lower() in SECRET_NAMES: findings.append((name,"secret/config file"))
            if re.search(r"(^|/)opportunities[^/]*\.db$",lower): findings.append((name,"legacy workspace database"))
    return findings

if __name__=="__main__":
    if len(sys.argv)!=2: raise SystemExit("Usage: python scripts/verify_release_package.py RELEASE.zip")
    issues=audit(sys.argv[1])
    if issues:
        for name,reason in issues: print(f"FAIL: {name}: {reason}")
        raise SystemExit(1)
    print("PASS: no database, secret, browser-profile or user-upload artifacts found")
