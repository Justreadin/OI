#!/usr/bin/env python3
"""Generate local secret values. Print once; store in a secret manager."""
import secrets
try:
    from cryptography.fernet import Fernet
except ImportError as exc:
    raise SystemExit("Install requirements-v16.txt first") from exc
print("SECRET_KEY=" + secrets.token_urlsafe(48))
print("GMAIL_TOKEN_ENCRYPTION_KEY=" + Fernet.generate_key().decode())
