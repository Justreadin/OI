"""Evidence asset creation and integrity services."""
from __future__ import annotations
import hashlib, mimetypes, os, uuid
from pathlib import Path
from sqlalchemy.orm import Session
from app.legacy.models import EvidenceAsset, EvidenceAssetVersion, CVRecommendation
from app.services.application.evidence_storage import get_evidence_storage

CATEGORY_MAP = {"resume":"cv", "cv":"cv", "cover_letter":"cover_letter", "portfolio":"portfolio", "transcript":"transcript", "writing_sample":"writing_sample", "certificate":"certificate", "reference":"reference", "supporting":"supporting"}

def create_asset_version(db: Session, *, data: bytes, filename: str, category: str, extracted_text: str = "", page_count: int | None = None, title: str | None = None, cv_track: str = "", cv_variant_key: str = "", cv_variant_label: str = ""):
    category = CATEGORY_MAP.get(category, category)
    digest = hashlib.sha256(data).hexdigest()
    # Exact duplicate bytes in the same logical CV variant are not silently versioned twice.
    asset = None
    if category == "cv" and cv_variant_key:
        asset = db.query(EvidenceAsset).filter_by(category="cv", cv_variant_key=cv_variant_key, status="active").first()
    if asset is None:
        asset = EvidenceAsset(asset_key=uuid.uuid4().hex, title=(title or Path(filename).stem)[:500], category=category,
            provenance_type="user_uploaded", provenance_details="Uploaded by candidate; issuer/content not independently verified.",
            cv_track=cv_track[:100], cv_variant_key=(cv_variant_key or ("cv-"+uuid.uuid4().hex[:10])) if category == "cv" else "",
            cv_variant_label=(cv_variant_label or title or Path(filename).stem)[:180] if category == "cv" else "")
        db.add(asset); db.flush()
    previous = db.query(EvidenceAssetVersion).filter_by(evidence_asset_id=asset.id).order_by(EvidenceAssetVersion.version_number.desc()).first()
    if previous and previous.sha256 == digest:
        return asset, previous, True
    version_number = (previous.version_number + 1) if previous else 1
    ext = Path(filename).suffix.lower()
    key = f"assets/{asset.asset_key}/v{version_number}-{uuid.uuid4().hex}{ext}"
    storage = get_evidence_storage()
    stored = storage.put(data, key)
    mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    version = EvidenceAssetVersion(evidence_asset_id=asset.id, version_number=version_number,
        original_filename=Path(filename).name[:500], storage_backend=stored.backend, storage_key=stored.key,
        sha256=stored.sha256, mime_type=mime, file_extension=ext, file_size_bytes=stored.size_bytes,
        page_count=page_count, extracted_text=(extracted_text or "")[:100000],
        extraction_status="completed" if extracted_text else "empty_or_unsupported", extraction_version="basic-1")
    db.add(version); db.flush(); asset.current_version_id=version.id
    return asset, version, False

def verify_asset_version(version: EvidenceAssetVersion) -> dict:
    storage = get_evidence_storage()
    if version.storage_backend != storage.backend:
        return {"ok": False, "reason": "storage_backend_unavailable"}
    if not storage.exists(version.storage_key):
        return {"ok": False, "reason": "missing_object"}
    actual = storage.sha256(version.storage_key)
    return {"ok": actual == version.sha256, "reason": "ok" if actual == version.sha256 else "checksum_mismatch", "sha256": actual}

def record_cv_recommendation(db: Session, *, opportunity_id: int, asset_id: int, version_id: int, rationale: str, selected: bool = False, overridden: bool = False, note: str = ""):
    row=CVRecommendation(opportunity_id=opportunity_id,evidence_asset_id=asset_id,evidence_asset_version_id=version_id,
        rationale=rationale,selected=selected,overridden=overridden,candidate_selection_note=note)
    db.add(row); return row


def recommend_cv_assets(db: Session, job):
    """Transparent heuristic ranking; returns reasons, never an automatic selection."""
    import re, uuid
    run_id=uuid.uuid4().hex
    tokens=lambda value: {x for x in re.findall(r"[a-z0-9]+", (value or "").lower()) if len(x)>2}
    role_tokens=tokens(f"{job.track} {job.title}")
    ranked=[]
    assets=db.query(EvidenceAsset).filter_by(category="cv",status="active").all()
    for asset in assets:
        version=db.get(EvidenceAssetVersion,asset.current_version_id) if asset.current_version_id else None
        if not version: continue
        score=0.0; reasons=[]
        track=(asset.cv_track or "").strip().lower()
        if track and job.track and (track==job.track.lower() or track in job.track.lower() or job.track.lower() in track):
            score+=50; reasons.append(f"CV track '{asset.cv_track}' matches opportunity track '{job.track}'.")
        label_tokens=tokens(f"{asset.title} {asset.cv_variant_label}")
        label_overlap=role_tokens & label_tokens
        if label_overlap:
            points=min(30, 10*len(label_overlap)); score+=points
            reasons.append("Variant label overlaps role signals: " + ", ".join(sorted(label_overlap)) + ".")
        cv_tokens=tokens(version.extracted_text)
        overlap=role_tokens & cv_tokens
        if overlap:
            points=min(20, 5*len(overlap)); score+=points
            reasons.append("Extracted CV text contains role-related terms: " + ", ".join(sorted(overlap)) + ".")
        if not reasons: reasons.append("No strong track or text alignment signal was found; review manually.")
        ranked.append({"asset":asset,"version":version,"score":score,"rationale":" ".join(reasons)})
    ranked.sort(key=lambda x:(x["score"],x["asset"].updated_at),reverse=True)
    for rank,item in enumerate(ranked,1):
        row=CVRecommendation(opportunity_id=job.id,evidence_asset_id=item["asset"].id,evidence_asset_version_id=item["version"].id,
            rationale=item["rationale"],recommendation_run_id=run_id,rank_score=item["score"])
        db.add(row)
        item["rank"]=rank
    db.commit()
    return [{"asset_id":x["asset"].id,"version_id":x["version"].id,"title":x["asset"].title,
        "variant":x["asset"].cv_variant_label,"filename":x["version"].original_filename,
        "score":x["score"],"rank":x["rank"],"rationale":x["rationale"]} for x in ranked]
