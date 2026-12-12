"""Opt-in staging canaries for provider capabilities. Never run against production by accident."""
from __future__ import annotations
import os, uuid

def main():
    if os.getenv("APP_ENV","development").lower() == "production":
        raise SystemExit("Refusing to run provider canaries in production")
    required=["CLOUDINARY_CLOUD_NAME","CLOUDINARY_API_KEY","CLOUDINARY_API_SECRET","CLAMAV_HOST","REDIS_URL"]
    missing=[x for x in required if not os.getenv(x)]
    if missing: raise SystemExit("Missing staging variables: "+", ".join(missing))
    from app.cloudinary_storage import CloudinaryStorage
    from app.upload_security import clamav_scan
    import redis
    redis_client=redis.Redis.from_url(os.environ["REDIS_URL"],socket_connect_timeout=3,socket_timeout=3)
    if not redis_client.ping(): raise RuntimeError("Redis ping failed")
    cloud=CloudinaryStorage(); key=f"oi/canary/{uuid.uuid4().hex}.txt"; payload=b"OI staging storage canary\n"
    stored=cloud.put(payload,key,resource_type="raw",content_type="text/plain")
    try:
        fetched=cloud.get(stored.key,resource_type="raw")
        if fetched != payload: raise RuntimeError("Cloudinary read-back mismatch")
        if not cloud.verify(stored.key,stored.sha256,resource_type="raw")["ok"]: raise RuntimeError("Cloudinary checksum mismatch")
        clean=clamav_scan(payload,os.environ["CLAMAV_HOST"],int(os.getenv("CLAMAV_PORT","3310")))
        if clean.get("status") not in {"clean","ok","scanned_clean"}: raise RuntimeError(f"Unexpected ClamAV clean sample result: {clean}")
        # EICAR is a harmless industry-standard antivirus test signature.
        eicar=b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
        detected=False
        try: clamav_scan(eicar,os.environ["CLAMAV_HOST"],int(os.getenv("CLAMAV_PORT","3310")))
        except ValueError as exc:
            detected="Malware detected" in str(exc)
        if not detected: raise RuntimeError("ClamAV did not detect the EICAR test signature")
        print("PASS: Redis ping, Cloudinary upload/read/checksum and ClamAV clean/infected sample canaries")
    finally:
        result=cloud.delete(stored.key,resource_type="raw")
        if isinstance(result,dict) and result.get("result") not in {"ok","not found"}:
            raise RuntimeError("Canary object cleanup was not confirmed")

if __name__=="__main__": main()
