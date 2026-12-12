#!/usr/bin/env python3
"""Fail-closed configuration preflight for Opportunity Intelligence v16.

Usage: python scripts/v16_preflight.py [--mode local|production]
This validates configuration shape only; it does not contact or mutate providers.
"""
from __future__ import annotations
import argparse, json, os, sys
from pathlib import Path


def check(label: str, ok: bool, detail: str, errors: list[str], warnings: list[str]):
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {label}: {detail}")
    if not ok: errors.append(label)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("local", "production"), default="local")
    args = parser.parse_args()
    prod = args.mode == "production"
    errors: list[str] = []; warnings: list[str] = []
    env = os.environ
    project = env.get("FIREBASE_PROJECT_ID", "").strip()
    check("Firebase project", bool(project) and not project.startswith("your-"), "project ID configured" if project else "FIREBASE_PROJECT_ID is missing", errors, warnings)
    check("Firebase web config", all(env.get(k, "").strip() and not env.get(k, "").startswith("your-") for k in ("FIREBASE_WEB_API_KEY", "FIREBASE_AUTH_DOMAIN", "FIREBASE_APP_ID")), "web API key, auth domain and app ID configured", errors, warnings)
    sa_json = env.get("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
    sa_path = env.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    adc = bool(env.get("GOOGLE_APPLICATION_CREDENTIALS")) and Path(sa_path).is_file()
    sa_ok = False
    if sa_json:
        try:
            sa = json.loads(sa_json); sa_ok = bool(sa.get("client_email") and sa.get("private_key") and sa.get("project_id"))
            if sa_ok and project and sa.get("project_id") != project:
                errors.append("Firebase service account project mismatch"); sa_ok = False
        except Exception: sa_ok = False
    elif adc:
        try:
            sa = json.loads(Path(sa_path).read_text()); sa_ok = bool(sa.get("client_email") and sa.get("private_key") and (not project or sa.get("project_id") == project))
        except Exception: sa_ok = False
    check("Firebase Admin credentials", sa_ok, "service-account credentials parse and match project" if sa_ok else "set FIREBASE_SERVICE_ACCOUNT_JSON or a valid GOOGLE_APPLICATION_CREDENTIALS file", errors, warnings)
    cloud = all(env.get(k, "").strip() and not env.get(k, "").startswith("your-") for k in ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"))
    check("Cloudinary", cloud, "cloud name, API key and secret configured" if cloud else "Cloudinary credentials incomplete", errors, warnings)
    check("Evidence storage backend", env.get("OI_EVIDENCE_STORAGE_BACKEND", "cloudinary").lower() == "cloudinary", "Cloudinary selected" if env.get("OI_EVIDENCE_STORAGE_BACKEND", "cloudinary").lower() == "cloudinary" else "v16 requires Cloudinary", errors, warnings)
    if prod:
        check("APP_ENV", env.get("APP_ENV", "").lower() == "production", "APP_ENV=production" if env.get("APP_ENV", "").lower() == "production" else "set APP_ENV=production", errors, warnings)
        check("Public application URL", env.get("APP_BASE_URL", "").startswith("https://"), "HTTPS base URL configured" if env.get("APP_BASE_URL", "").startswith("https://") else "APP_BASE_URL must be an HTTPS URL", errors, warnings)
        check("Firebase emulator disabled", not env.get("FIRESTORE_EMULATOR_HOST") and not env.get("FIREBASE_AUTH_EMULATOR_HOST"), "no emulator endpoints configured" if not (env.get("FIRESTORE_EMULATOR_HOST") or env.get("FIREBASE_AUTH_EMULATOR_HOST")) else "remove emulator endpoints", errors, warnings)
        check("Secret key", len(env.get("SECRET_KEY", "")) >= 32 and env.get("SECRET_KEY") != "change-me-too", "non-default secret configured" if len(env.get("SECRET_KEY", "")) >= 32 and env.get("SECRET_KEY") != "change-me-too" else "set a random SECRET_KEY of at least 32 characters", errors, warnings)
        check("Browser data directory", bool(env.get("BROWSER_DATA_DIR", "").strip()), "persistent volume path configured" if env.get("BROWSER_DATA_DIR", "").strip() else "set BROWSER_DATA_DIR to a mounted persistent volume path", errors, warnings)
        check("Distributed rate limiting", bool(env.get("REDIS_URL", "").strip()), "Redis URL configured" if env.get("REDIS_URL", "").strip() else "set REDIS_URL for shared rate-limit counters", errors, warnings)
        check("Ingress/WAF attestation", env.get("EDGE_RATE_LIMITING_VERIFIED", "false").lower() in {"1","true","yes"}, "operator attested ingress/WAF and origin lock-down" if env.get("EDGE_RATE_LIMITING_VERIFIED", "false").lower() in {"1","true","yes"} else "test ingress limits and origin lock-down, then set EDGE_RATE_LIMITING_VERIFIED=true", errors, warnings)
        check("Browser egress verification", env.get("BROWSER_EGRESS_PROXY_VERIFIED", "false").lower() in {"1","true","yes"} or env.get("BROWSER_ENABLED", "false").lower() not in {"1","true","yes"}, "browser remains disabled or proxy is operator-verified" if env.get("BROWSER_EGRESS_PROXY_VERIFIED", "false").lower() in {"1","true","yes"} or env.get("BROWSER_ENABLED", "false").lower() not in {"1","true","yes"} else "run scripts/v17_egress_proxy_conformance.py before enabling browser automation", errors, warnings)
    gmail_key = env.get("GMAIL_TOKEN_ENCRYPTION_KEY", "").strip()
    if gmail_key:
        try:
            from cryptography.fernet import Fernet
            Fernet(gmail_key.encode()); gmail_key_ok = True
        except Exception: gmail_key_ok = False
        check("Gmail token encryption key", gmail_key_ok, "valid Fernet key" if gmail_key_ok else "invalid Fernet key", errors, warnings)
    else:
        warnings.append("Gmail not configured; mailbox connection and send features remain unavailable")
        print("[WARN] Gmail: optional; configure Google OAuth client and Fernet key before enabling mailbox workflows")
    oauth = env.get("GOOGLE_OAUTH_CLIENT_CONFIG", "").strip()
    if oauth:
        try:
            parsed = json.loads(oauth); client = parsed.get("web") or parsed.get("installed") or {}
            oauth_ok = bool(client.get("client_id") and client.get("client_secret"))
        except Exception: oauth_ok = False
        check("Google OAuth client", oauth_ok, "OAuth client JSON is valid" if oauth_ok else "OAuth client JSON is incomplete/invalid", errors, warnings)
    elif prod and gmail_key:
        check("Google OAuth client", False, "configure GOOGLE_OAUTH_CLIENT_CONFIG when Gmail encryption is configured", errors, warnings)
    print("\n" + ("PREFLIGHT FAILED: " + ", ".join(dict.fromkeys(errors)) if errors else "PREFLIGHT PASSED: configuration shape is valid; provider connectivity and security tests are still required."))
    return 1 if errors else 0

if __name__ == "__main__": raise SystemExit(main())
