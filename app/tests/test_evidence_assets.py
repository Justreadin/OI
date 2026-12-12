import hashlib
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import EvidenceAsset, EvidenceAssetVersion, Application, Job, ProfileRecord, ProfileVersion
from app.evidence_storage import LocalEvidenceStorage
from app.evidence_service import create_asset_version, verify_asset_version, recommend_cv_assets


def make_db():
    engine=create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    return engine,sessionmaker(bind=engine,autoflush=False)()


def test_local_storage_atomic_write_and_checksum(tmp_path):
    storage=LocalEvidenceStorage(str(tmp_path))
    data=b'%PDF-1.7 sample evidence'
    stored=storage.put(data,'assets/test/v1.pdf')
    assert stored.sha256==hashlib.sha256(data).hexdigest()
    assert storage.exists(stored.key)
    assert storage.get(stored.key)==data
    assert storage.sha256(stored.key)==stored.sha256


def test_cv_variant_creates_immutable_versions_and_duplicate_is_idempotent(tmp_path,monkeypatch):
    monkeypatch.setenv('OI_EVIDENCE_STORAGE_DIR',str(tmp_path))
    engine,db=make_db()
    try:
        asset,v1,duplicate=create_asset_version(db,data=b'first cv',filename='product.pdf',category='resume',cv_variant_key='product',cv_variant_label='Product CV')
        db.commit()
        assert not duplicate and asset.category=='cv' and v1.version_number==1
        asset2,v2,duplicate=create_asset_version(db,data=b'second cv',filename='product-v2.pdf',category='resume',cv_variant_key='product',cv_variant_label='Product CV')
        db.commit()
        assert asset2.id==asset.id and v2.version_number==2 and not duplicate
        asset3,v3,duplicate=create_asset_version(db,data=b'second cv',filename='duplicate.pdf',category='resume',cv_variant_key='product',cv_variant_label='Product CV')
        db.commit()
        assert asset3.id==asset.id and v3.id==v2.id and duplicate
        assert db.query(EvidenceAssetVersion).filter_by(evidence_asset_id=asset.id).count()==2
        assert verify_asset_version(v2)['ok'] is True
    finally: db.close();engine.dispose()


def test_application_can_reference_exact_cv_version_and_profile_versions_remain_separate(tmp_path,monkeypatch):
    monkeypatch.setenv('OI_EVIDENCE_STORAGE_DIR',str(tmp_path))
    engine,db=make_db()
    try:
        job=Job(source='test',company='Example',title='PM',location='Remote',url='https://example.org/pm',description='')
        db.add(job);db.commit()
        app=Application(job_id=job.id)
        record=ProfileRecord(record_type='experience',record_key='x',title='Experience')
        db.add_all([app,record]);db.commit()
        pv=ProfileVersion(record_id=record.id,version_label='1.0',version_number=1,status='published',snapshot_json='{}',content_hash='original-hash')
        db.add(pv)
        asset,version,_=create_asset_version(db,data=b'cv bytes',filename='cv.pdf',category='cv',cv_variant_key='default')
        db.commit()
        app.cv_evidence_asset_id=asset.id;app.cv_evidence_asset_version_id=version.id;db.commit()
        assert app.cv_evidence_asset_id==asset.id and app.cv_evidence_asset_version_id==version.id
        assert db.get(ProfileVersion,pv.id).content_hash=='original-hash'
    finally: db.close();engine.dispose()


def test_cv_recommendations_are_explainable_and_candidate_selection_is_not_automatic(tmp_path,monkeypatch):
    monkeypatch.setenv('OI_EVIDENCE_STORAGE_DIR',str(tmp_path))
    engine,db=make_db()
    try:
        job=Job(source='test',company='Example',title='Product Manager',track='Product',location='Remote',url='https://example.org/product',description='Product roadmap and discovery')
        db.add(job);db.commit()
        asset,version,_=create_asset_version(db,data=b'Product roadmap discovery stakeholder research',filename='pm.pdf',category='cv',cv_variant_key='product',cv_variant_label='Product Management CV',cv_track='Product',extracted_text='Product roadmap discovery stakeholder research')
        db.commit()
        result=recommend_cv_assets(db,job)
        assert len(result)==1 and result[0]['asset_id']==asset.id
        assert result[0]['score']>0 and 'matches opportunity track' in result[0]['rationale']
        from app.models import CVRecommendation
        row=db.query(CVRecommendation).filter_by(opportunity_id=job.id).one()
        assert row.selected is False  # recommendation never silently selects a file
    finally: db.close();engine.dispose()
