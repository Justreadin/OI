#!/usr/bin/env python3
"""Idempotently migrate legacy CandidateDocument/EvidenceItem binaries into v15.4 assets.

Run against a COPY of the v15 database from the project root:
  python scripts/migrate_v154_evidence_assets.py --report migration_v154_report.json
The script never deletes or rewrites legacy rows or ProfileRecord/ProfileVersion snapshots.
"""
from __future__ import annotations
import argparse, json, os, hashlib, mimetypes, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from datetime import datetime, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base, SessionLocal, engine
from app.models import CandidateDocument, EvidenceItem, EvidenceAsset, EvidenceAssetVersion, LegacyEvidenceAssetMapping
from app.evidence_storage import get_evidence_storage


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--report', default='v154_migration_report.json')
    args=parser.parse_args()
    Base.metadata.create_all(bind=engine)
    db=SessionLocal()
    report={'started_at':datetime.now(timezone.utc).isoformat(),'candidate_documents':0,'evidence_items':0,'assets_created':0,'versions_created':0,'mappings_created':0,'missing_files':[],'unresolved_evidence_items':[],'errors':[]}
    storage=get_evidence_storage()
    try:
        docs=db.query(CandidateDocument).order_by(CandidateDocument.id).all()
        report['candidate_documents']=len(docs)
        for doc in docs:
            if db.query(LegacyEvidenceAssetMapping).filter_by(legacy_table='candidate_documents',legacy_record_id=str(doc.id)).first():
                continue
            source=Path(doc.stored_path)
            if not source.is_file():
                report['missing_files'].append({'table':'candidate_documents','id':doc.id,'path':doc.stored_path})
                continue
            data=source.read_bytes(); digest=hashlib.sha256(data).hexdigest()
            category='cv' if doc.category in {'resume','cv'} else doc.category
            asset=EvidenceAsset(asset_key=f'legacy-doc-{doc.id}',title=doc.original_name or f'Legacy document {doc.id}',category=category,
                provenance_type='migration_baseline',provenance_details='Migrated from CandidateDocument; original provenance retained in legacy record.',
                cv_variant_key=(f'legacy-cv-{doc.id}' if category=='cv' else ''),cv_variant_label=(doc.original_name if category=='cv' else ''))
            db.add(asset); db.flush(); report['assets_created']+=1
            ext=source.suffix.lower(); key=f'assets/{asset.asset_key}/v1-{digest[:16]}{ext}'
            stored=storage.put(data,key)
            version=EvidenceAssetVersion(evidence_asset_id=asset.id,version_number=1,original_filename=doc.original_name,
                storage_backend=stored.backend,storage_key=stored.key,sha256=stored.sha256,mime_type=doc.mime_type or mimetypes.guess_type(doc.original_name)[0] or 'application/octet-stream',
                file_extension=ext,file_size_bytes=len(data),extracted_text=doc.extracted_text or '',extraction_status='completed' if doc.extracted_text else 'empty_or_unsupported')
            db.add(version); db.flush(); asset.current_version_id=version.id; report['versions_created']+=1
            db.add(LegacyEvidenceAssetMapping(legacy_table='candidate_documents',legacy_record_id=str(doc.id),evidence_asset_id=asset.id,evidence_asset_version_id=version.id,mapping_method='legacy_document_import',mapping_status='mapped'))
            report['mappings_created']+=1
            # Pair an EvidenceItem only by exact path or deterministic document key.
            paired=db.query(EvidenceItem).filter((EvidenceItem.file_path==doc.stored_path)|(EvidenceItem.evidence_key==f'document:{doc.id}')).all()
            for item in paired:
                if not db.query(LegacyEvidenceAssetMapping).filter_by(legacy_table='evidence_items',legacy_record_id=str(item.id)).first():
                    db.add(LegacyEvidenceAssetMapping(legacy_table='evidence_items',legacy_record_id=str(item.id),evidence_asset_id=asset.id,evidence_asset_version_id=version.id,mapping_method='exact_path_pair',mapping_status='mapped'))
                    report['mappings_created']+=1
        db.flush()
        evidence_items=db.query(EvidenceItem).all(); report['evidence_items']=len(evidence_items)
        for item in evidence_items:
            if item.evidence_type=='file' and not db.query(LegacyEvidenceAssetMapping).filter_by(legacy_table='evidence_items',legacy_record_id=str(item.id)).first():
                report['unresolved_evidence_items'].append({'id':item.id,'evidence_key':item.evidence_key,'file_path':item.file_path})
        db.commit()
    except Exception as exc:
        db.rollback(); report['errors'].append(repr(exc)); raise
    finally:
        report['finished_at']=datetime.now(timezone.utc).isoformat()
        Path(args.report).write_text(json.dumps(report,indent=2,default=str))
        db.close()
    print(json.dumps(report,indent=2))

if __name__=='__main__': main()
