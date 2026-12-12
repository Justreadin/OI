#!/usr/bin/env python3
"""Read-only integrity report for evidence DB records and local storage objects."""
import json, sys, os
from pathlib import Path
from datetime import datetime, timezone
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.database import Base, SessionLocal, engine
from app.models import EvidenceAssetVersion
from app.evidence_storage import get_evidence_storage

Base.metadata.create_all(bind=engine)
storage=get_evidence_storage(); db=SessionLocal()
report={'checked_at':datetime.now(timezone.utc).isoformat(),'versions_checked':0,'missing_objects':[],'checksum_mismatches':[],'verified':0,'unreferenced_storage_objects':[]}
try:
    versions=db.query(EvidenceAssetVersion).all(); report['versions_checked']=len(versions)
    referenced=set()
    for version in versions:
        if version.storage_backend != storage.backend:
            report['missing_objects'].append({'version_id':version.id,'reason':'backend_unavailable','backend':version.storage_backend}); continue
        referenced.add(version.storage_key)
        if not storage.exists(version.storage_key):
            report['missing_objects'].append({'version_id':version.id,'storage_key':version.storage_key,'reason':'missing'}); continue
        actual=storage.sha256(version.storage_key)
        if actual != version.sha256:
            report['checksum_mismatches'].append({'version_id':version.id,'storage_key':version.storage_key,'expected':version.sha256,'actual':actual})
        else: report['verified']+=1
    if storage.backend=='local':
        for path in storage.root.rglob('*'):
            if path.is_file():
                key=path.relative_to(storage.root).as_posix()
                if key not in referenced: report['unreferenced_storage_objects'].append(key)
finally:
    db.close()
print(json.dumps(report,indent=2))
if report['missing_objects'] or report['checksum_mismatches']:
    raise SystemExit(2)
