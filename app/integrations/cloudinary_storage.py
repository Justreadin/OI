"""Cloudinary-backed private asset storage for OI v16."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib, io, os

@dataclass(frozen=True)
class CloudinaryObject:
    backend: str
    key: str
    sha256: str
    size_bytes: int
    secure_url: str
    resource_type: str

class CloudinaryStorage:
    backend="cloudinary"
    def __init__(self, cloud_name=None, api_key=None, api_secret=None, uploader=None, api=None):
        self.cloud_name=cloud_name or os.getenv("CLOUDINARY_CLOUD_NAME","")
        self.api_key=api_key or os.getenv("CLOUDINARY_API_KEY","")
        self.api_secret=api_secret or os.getenv("CLOUDINARY_API_SECRET","")
        if uploader is None or api is None:
            try:
                import cloudinary, cloudinary.uploader, cloudinary.api
            except ImportError as exc: raise RuntimeError("cloudinary package is required") from exc
            cloudinary.config(cloud_name=self.cloud_name,api_key=self.api_key,api_secret=self.api_secret,secure=True)
            uploader=cloudinary.uploader; api=cloudinary.api
        if not all([self.cloud_name,self.api_key,self.api_secret]): raise RuntimeError("Cloudinary credentials are not configured")
        self.uploader=uploader; self.api=api
    def put(self,data:bytes,key:str,*,resource_type="raw",content_type=None):
        digest=hashlib.sha256(data).hexdigest()
        result=self.uploader.upload(io.BytesIO(data),public_id=key,resource_type=resource_type,type="authenticated",overwrite=False,unique_filename=False, use_filename=False, context={"oi_sha256":digest})
        return CloudinaryObject(self.backend,result.get("public_id",key),digest,int(result.get("bytes",len(data))),result.get("secure_url", ""),result.get("resource_type",resource_type))
    def get(self,key:str,*,resource_type="raw"):
        import requests
        response=requests.get(self.signed_url(key,resource_type=resource_type),timeout=30)
        response.raise_for_status()
        return response.content
    def exists(self,key:str,*,resource_type="raw"):
        try:
            self.api.resource(key,resource_type=resource_type,type="authenticated")
            return True
        except Exception as exc:
            if getattr(exc,"http_code",None)==404: return False
            raise
    def stat(self,key:str,*,resource_type="raw"):
        result=self.api.resource(key,resource_type=resource_type,type="authenticated")
        return {"size_bytes":int(result.get("bytes",0))}
    def sha256(self,key:str,*,resource_type="raw"):
        return hashlib.sha256(self.get(key,resource_type=resource_type)).hexdigest()
    def signed_url(self,key:str,*,resource_type="raw",expires_at=None):
        from cloudinary.utils import private_download_url
        from datetime import datetime, timezone, timedelta
        expiry=expires_at or datetime.now(timezone.utc)+timedelta(minutes=5)
        return private_download_url(key, "", resource_type=resource_type, type="authenticated", expires_at=int(expiry.timestamp()), attachment=True)
    def _path(self,key): raise RuntimeError("Cloudinary assets do not have local filesystem paths")
    def delete(self,key:str,*,resource_type="raw"):
        return self.uploader.destroy(key,resource_type=resource_type,type="authenticated",invalidate=True)
    def verify(self,key:str,expected_sha256:str,*,resource_type="raw"):
        # Cloudinary metadata alone is not treated as proof of binary integrity.
        import requests
        url=self.signed_url(key,resource_type=resource_type)
        response=requests.get(url,timeout=30); response.raise_for_status()
        actual=hashlib.sha256(response.content).hexdigest()
        return {"ok":actual==expected_sha256,"expected_sha256":expected_sha256,"actual_sha256":actual}
