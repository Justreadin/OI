from pathlib import Path
from typing import get_args

from app.globalization import normalize_country, normalize_currency, validate_timezone, normalize_country_list
from app.v16_evolution_api import SubmissionEvent, ALLOWED_PROOF_TRANSITIONS
from app.v16_maintenance import reconcile_user_cloudinary_assets
from app.scoring import score_job_detailed


def test_global_country_currency_and_timezone_normalization():
    assert normalize_country("United Kingdom") == ("United Kingdom", "GB")
    assert normalize_country("JP") == ("Japan", "JP")
    assert normalize_currency("eur") == "EUR"
    assert validate_timezone("Europe/Paris") == "Europe/Paris"
    assert normalize_country_list("United Kingdom, JP, United Kingdom") == "United Kingdom|GB,Japan|JP"


def test_global_preferences_reject_unknown_country_currency_and_timezone():
    import pytest
    with pytest.raises(ValueError): normalize_country("Atlantis")
    with pytest.raises(ValueError): normalize_currency("ZZZ")
    with pytest.raises(ValueError): validate_timezone("Mars/Olympus")


def test_geographic_eligibility_is_candidate_relative_and_conservative():
    _, _, uk, _, _ = score_job_detailed(
        "Product Manager", "Remote", "Applicants must be based in the United Kingdom.",
        {"residence_country": "Canada"},
    )
    _, _, ca, _, _ = score_job_detailed(
        "Product Manager", "Remote", "Applicants must be based in the United Kingdom.",
        {"residence_country": "United Kingdom"},
    )
    _, _, unknown, _, _ = score_job_detailed(
        "Product Manager", "Remote", "Remote role; eligible countries not stated.", {},
    )
    assert uk == "restricted"
    assert ca == "likely"
    assert unknown == "verify"


def test_candidate_api_cannot_promote_submission_to_receipt_confirmed():
    allowed = get_args(SubmissionEvent.model_fields["new_status"].annotation)
    assert "receipt_confirmed" not in allowed
    assert "receipt_confirmed" not in ALLOWED_PROOF_TRANSITIONS["submitted"]


class _Snap:
    def __init__(self, doc_id, data, reference=None):
        self.id=doc_id; self._data=data; self.reference=reference
    def to_dict(self): return dict(self._data)

class _Doc:
    def __init__(self, doc_id, data): self.id=doc_id; self.data=data; self.reference=self
    def to_dict(self): return dict(self.data)
    def set(self, changes, merge=False): self.data.update(changes)

class _Collection:
    def __init__(self, rows): self.rows=rows
    def stream(self): return [_Snap(k,v,d) for k,(v,d) in self.rows.items()]

class _UserRef:
    def __init__(self, operations, assets): self.rows={"asset_upload_operations":operations,"evidence_assets":assets}
    def collection(self,name): return _Collection(self.rows[name])

class _Cloud:
    def __init__(self, existing): self.existing=set(existing); self.deleted=[]
    def exists(self,key,resource_type="raw"): return key in self.existing
    def delete(self,key,resource_type="raw"):
        self.deleted.append(key); self.existing.discard(key); return {"result":"ok"}


def test_account_deletion_reconciles_upload_pending_cloudinary_object():
    operation=_Doc("op-1",{"storage_key":"oi/users/u/evidence/a/v1.bin","status":"upload_pending"})
    user=_UserRef({"op-1":(operation.data,operation)}, {})
    cloud=_Cloud({"oi/users/u/evidence/a/v1.bin"})
    reconcile_user_cloudinary_assets(user,cloud,"u")
    assert cloud.deleted == ["oi/users/u/evidence/a/v1.bin"]
    assert operation.data["status"] == "reconciled_deleted"


def test_account_deletion_stops_when_cloudinary_state_is_uncertain():
    class BrokenCloud(_Cloud):
        def exists(self,key,resource_type="raw"): raise TimeoutError("provider unavailable")
    operation=_Doc("op-2",{"storage_key":"oi/users/u/evidence/b/v1.bin","status":"upload_pending"})
    user=_UserRef({"op-2":(operation.data,operation)}, {})
    import pytest
    with pytest.raises(TimeoutError): reconcile_user_cloudinary_assets(user,BrokenCloud(set()),"u")
    assert operation.data["status"] == "upload_pending"


def test_browser_profile_has_no_bundled_candidate_identity():
    from app.browser_assistant import _profile_values
    values=_profile_values()
    assert values["name"] == ""
    assert values["email"] == ""
    assert values["country"] == ""


def test_v16_workspace_frontend_exposes_global_preferences():
    html=Path("app/static/v16_workspace.html").read_text()
    assert 'data-primary="settings"' in html and 'id="preferences"' in html
    assert 'id="pref-country"' in html
    assert 'id="pref-currency"' in html
    assert 'id="pref-timezone"' in html


def test_shared_opportunity_stores_global_geography_without_inference():
    from app.firestore_shared import SharedOpportunityStore
    from tests.test_firestore_shared import DB
    db=DB(); repo=SharedOpportunityStore(db)
    repo.upsert_opportunity(
        canonical_key="global-1",
        payload={"title":"Researcher","location":"Remote"},
        source={"source":"global-board","url":"https://example.org/role"},
    )
    geo=repo.get_opportunity("global-1")["geography"]
    assert geo["location_text"] == "Remote"
    assert geo["country_codes"] == []
    assert geo["eligible_country_codes"] == []
    assert geo["eligibility_status"] == "unknown"


def test_shared_opportunity_normalizes_explicit_global_country_and_currency():
    from app.firestore_shared import SharedOpportunityStore
    from tests.test_firestore_shared import DB
    db=DB(); repo=SharedOpportunityStore(db)
    repo.upsert_opportunity(
        canonical_key="global-2",
        payload={"title":"Analyst","geography":{"country":"Japan","eligible_country_codes":["JP"],"eligibility_status":"explicitly_eligible"},"compensation":{"amount":90000,"currency":"jpy","period":"annual"}},
        source={"source":"global-board","url":"https://example.org/role-2"},
    )
    row=repo.get_opportunity("global-2")
    assert row["geography"]["country_code"] == "JP"
    assert row["geography"]["eligible_country_codes"] == ["JP"]
    assert row["compensation"]["currency"] == "JPY"


def test_production_rate_limiter_fails_closed_without_redis(monkeypatch):
    import pytest
    from app import v16_app
    monkeypatch.setattr(v16_app.settings,"app_env","production")
    monkeypatch.delenv("REDIS_URL",raising=False)
    monkeypatch.setattr(v16_app,"_REDIS_LIMITER",None)
    with pytest.raises(RuntimeError,match="REDIS_URL"):
        v16_app._distributed_limit("test-key")


def test_browser_stays_disabled_until_proxy_verification(monkeypatch):
    import asyncio, pytest
    from app.browser_assistant import _browser
    monkeypatch.setenv("APP_ENV","production")
    monkeypatch.setenv("BROWSER_EGRESS_PROXY","http://proxy.example:8080")
    monkeypatch.setenv("BROWSER_EGRESS_PROXY_VERIFIED","false")
    with pytest.raises(RuntimeError,match="SSRF conformance"):
        asyncio.run(_browser("uid-1","https://example.org/apply"))


def test_google_oauth_revocation_uses_provider_endpoint(monkeypatch):
    from app import gmail_service
    class Response:
        status_code=200
        def raise_for_status(self): pass
    calls=[]
    monkeypatch.setattr(gmail_service.httpx,"post",lambda *a,**k:(calls.append((a,k)) or Response()))
    result=gmail_service.revoke_token({"refresh_token":"refresh-token"})
    assert result["status"] == "revoked_or_already_invalid"
    assert calls[0][0][0] == "https://oauth2.googleapis.com/revoke"


def test_profile_mutations_require_optimistic_draft_version():
    from app.workspace_api import ProfileDraft, PublishRequest
    assert ProfileDraft.model_fields["expected_draft_version_id"].is_required()
    assert PublishRequest.model_fields["expected_draft_version_id"].is_required()


def test_request_size_middleware_rejects_oversize_stream_without_buffering():
    import asyncio
    from app.v16_app import RequestSizeLimitMiddleware
    messages=[{"type":"http.request","body":b"1234","more_body":False}]
    sent=[]
    async def receive(): return messages.pop(0)
    async def send(message): sent.append(message)
    async def app(scope,receive,send): await receive()
    middleware=RequestSizeLimitMiddleware(app,max_bytes=3)
    scope={"type":"http","method":"POST","path":"/upload","headers":[]}
    asyncio.run(middleware(scope,receive,send))
    assert any(x.get("type")=="http.response.start" and x.get("status")==413 for x in sent)
