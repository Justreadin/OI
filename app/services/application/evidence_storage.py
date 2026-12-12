"""Backend-independent private evidence storage."""
from __future__ import annotations
import hashlib, os, tempfile
from pathlib import Path
from dataclasses import dataclass
from app.core.config import settings

@dataclass(frozen=True)
class StoredObject:
    backend: str
    key: str
    sha256: str
    size_bytes: int

class LocalEvidenceStorage:
    backend = "local"
    def __init__(self, root: str | None = None):
        self.root = Path(root or os.getenv("OI_EVIDENCE_STORAGE_DIR") or os.getenv("CANDIDATE_ASSET_DIR", "./candidate_assets")).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
    def _path(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if self.root not in candidate.parents:
            raise ValueError("Invalid storage key")
        return candidate
    def put(self, data: bytes, key: str) -> StoredObject:
        target = self._path(key); target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".upload-", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data); fh.flush(); os.fsync(fh.fileno())
            os.replace(tmp, target)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
        digest = hashlib.sha256(data).hexdigest()
        if self.sha256(key) != digest:
            raise IOError("Stored object checksum verification failed")
        return StoredObject(self.backend, key, digest, len(data))
    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()
    def exists(self, key: str) -> bool:
        return self._path(key).is_file()
    def stat(self, key: str) -> dict:
        p=self._path(key); st=p.stat()
        return {"size_bytes": st.st_size}
    def sha256(self, key: str) -> str:
        h=hashlib.sha256()
        with self._path(key).open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024*1024), b""): h.update(chunk)
        return h.hexdigest()
    def delete(self, key: str) -> None:
        p=self._path(key)
        if p.exists(): p.unlink()

def get_evidence_storage():
    backend = os.getenv("OI_EVIDENCE_STORAGE_BACKEND", "local").lower()
    if backend == "local": return LocalEvidenceStorage()
    if backend == "cloudinary":
        from app.services.integrations.cloudinary_storage import CloudinaryStorage
        return CloudinaryStorage()
    if backend == "firebase":
        raise RuntimeError("Firebase Storage is not part of OI; Cloudinary is the production asset store.")
    if backend == "local" and settings.app_env.lower() in {"production", "prod"}:
        raise RuntimeError("Local evidence storage is prohibited in production; configure Cloudinary.")
    raise ValueError(f"Unsupported evidence storage backend: {backend}")
