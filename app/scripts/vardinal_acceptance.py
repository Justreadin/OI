"""Explicit, opt-in provider and production acceptance checks for Vardinal.

Offline mode only reports configured integrations. Live mode can contact providers,
write/delete a disposable Firestore probe and upload/download/delete a disposable
Cloudinary object. It is intentionally impossible to run live writes accidentally.
"""
from __future__ import annotations
import argparse, asyncio, json, os, secrets, sys
from datetime import datetime, timezone


def configured_provider_matrix():
    from app.config import settings
    return {
        "Greenhouse": bool(settings.csv(settings.greenhouse_board_tokens)),
        "Ashby": bool(settings.csv(settings.ashby_board_names)),
        "Lever": bool(settings.csv(settings.lever_sites)),
        "SmartRecruiters": bool(settings.csv(settings.smartrecruiters_companies)),
        "Recruitee": bool(settings.csv(settings.recruitee_companies)),
        "Workable": bool(settings.csv(settings.workable_accounts)),
        "Personio": bool(settings.csv(settings.personio_accounts)),
        "Workday": bool(settings.csv(settings.workday_boards)),
        "BambooHR": bool(settings.csv(settings.bamboohr_companies)),
        "Breezy HR": bool(settings.csv(settings.breezy_boards)),
        "Teamtailor": bool(settings.csv(settings.teamtailor_feeds)),
        "Rippling": bool(settings.csv(settings.rippling_boards)),
        "USAJOBS": bool(settings.usajobs_api_key and settings.usajobs_user_agent),
        "Adzuna": bool(settings.adzuna_app_id and settings.adzuna_app_key),
        "Brave Search": bool(settings.brave_search_api_key),
    }


async def provider_smoke_tests():
    from app.config import settings
    from app import sources
    class Sink:
        def __init__(self): self.count=0
        def ingest(self,*args,**kwargs): self.count+=1; return 1
    providers=[]
    sink=Sink()
    jobs=[
        ("Greenhouse", sources.greenhouse, settings.csv(settings.greenhouse_board_tokens)),
        ("Ashby", sources.ashby, settings.csv(settings.ashby_board_names)),
        ("Lever", sources.lever, settings.csv(settings.lever_sites)),
        ("SmartRecruiters", sources.smartrecruiters, settings.csv(settings.smartrecruiters_companies)),
        ("Recruitee", sources.recruitee, settings.csv(settings.recruitee_companies)),
        ("Workable", sources.workable, settings.csv(settings.workable_accounts)),
        ("Personio", sources.personio, settings.csv(settings.personio_accounts)),
        ("Workday", sources.workday, settings.csv(settings.workday_boards)),
        ("BambooHR", sources.bamboohr, settings.csv(settings.bamboohr_companies)),
        ("Breezy HR", sources.breezy, settings.csv(settings.breezy_boards)),
        ("Teamtailor", sources.teamtailor, settings.csv(settings.teamtailor_feeds)),
        ("Rippling", sources.rippling, settings.csv(settings.rippling_boards)),
    ]
    for name, collector, targets in jobs:
        if not targets:
            providers.append({"provider":name,"status":"not_configured"}); continue
        try:
            count=await collector(sink,targets)
            providers.append({"provider":name,"status":"passed","new_records_observed":int(count or 0),"sink_records":sink.count})
        except Exception as exc:
            providers.append({"provider":name,"status":"failed","error":str(exc)[:300]})
    if settings.usajobs_api_key and settings.usajobs_user_agent:
        try:
            count=await sources.usajobs(sink,settings.usajobs_api_key,settings.usajobs_user_agent)
            providers.append({"provider":"USAJOBS","status":"passed","new_records_observed":int(count or 0)})
        except Exception as exc: providers.append({"provider":"USAJOBS","status":"failed","error":str(exc)[:300]})
    else: providers.append({"provider":"USAJOBS","status":"not_configured"})
    if settings.adzuna_app_id and settings.adzuna_app_key and settings.csv(settings.adzuna_countries):
        try:
            import re
            country=next((x.lower() for x in settings.csv(settings.adzuna_countries) if re.fullmatch(r"[a-z]{2}",x.lower())),None)
            if not country: raise RuntimeError("No valid Adzuna country code configured")
            async with await sources._client() as client:
                response=await client.get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1",params={"app_id":settings.adzuna_app_id,"app_key":settings.adzuna_app_key,"results_per_page":1,"what":"product manager"})
                response.raise_for_status(); response.json()
            providers.append({"provider":"Adzuna","status":"passed","country_tested":country,"read_only":True})
        except Exception as exc: providers.append({"provider":"Adzuna","status":"failed","error":str(exc)[:300]})
    else: providers.append({"provider":"Adzuna","status":"not_configured"})
    if settings.brave_search_api_key:
        try:
            async with __import__("httpx").AsyncClient(timeout=sources.TIMEOUT,headers=sources._brave_headers()) as client:
                await sources._brave_get_json(client,"https://api.search.brave.com/res/v1/web/search",{"q":"official employer careers opportunities","count":1,"country":"ALL","search_lang":"en"})
            providers.append({"provider":"Brave Search","status":"passed","read_only":True})
        except Exception as exc: providers.append({"provider":"Brave Search","status":"failed","error":str(exc)[:300]})
    else: providers.append({"provider":"Brave Search","status":"not_configured"})
    return providers


def production_service_checks():
    from app.firestore_repositories import FirestoreClient
    from app.cloudinary_storage import CloudinaryStorage
    results=[]
    # Firestore: create, read back, then delete a disposable health probe.
    db=FirestoreClient().client
    probe_id="acceptance-"+secrets.token_hex(8)
    ref=db.collection("system_acceptance_checks").document(probe_id)
    payload={"kind":"release_acceptance","created_at":datetime.now(timezone.utc).isoformat(),"disposable":True}
    ref.create(payload)
    readback=ref.get().to_dict() or {}
    if readback.get("kind")!="release_acceptance": raise RuntimeError("Firestore read-after-write mismatch")
    ref.delete(); results.append({"service":"Firestore","status":"passed","write_read_delete":True})
    # Cloudinary: authenticated upload, download hash verification and deletion.
    storage=CloudinaryStorage()
    key="vardinal-acceptance/"+secrets.token_hex(12)
    data=b"vardinal-release-acceptance:"+secrets.token_bytes(24)
    obj=storage.put(data,key,resource_type="raw",content_type="application/octet-stream")
    try:
        if storage.get(obj.key,resource_type="raw")!=data: raise RuntimeError("Cloudinary binary round-trip mismatch")
        deleted=storage.delete(obj.key,resource_type="raw")
        results.append({"service":"Cloudinary","status":"passed","binary_round_trip":True,"delete_result":deleted.get("result") if isinstance(deleted,dict) else str(deleted)})
    except Exception:
        try: storage.delete(obj.key,resource_type="raw")
        except Exception: pass
        raise
    return results


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--live-providers",action="store_true",help="Contact configured external ATS providers using configured credentials/board IDs")
    parser.add_argument("--live-production",action="store_true",help="Write/delete disposable Firestore and Cloudinary acceptance probes")
    args=parser.parse_args()
    matrix=configured_provider_matrix()
    report={"generated_at":datetime.now(timezone.utc).isoformat(),"mode":"live" if (args.live_providers or args.live_production) else "preflight","configured_providers":matrix,"provider_results":[],"production_services":[],"manual_gates":["Firebase Authentication/OAuth redirect and token refresh","Gmail OAuth, draft/send idempotency and revocation","Browser assistant network egress isolation and no-submit boundary","Firestore production rules/indexes and backup/restore","Cloudinary access policy, retention and recovery","Browser visual and keyboard acceptance","Production deployment/rollback and worker concurrency"]}
    if args.live_providers:
        report["provider_results"]=asyncio.run(provider_smoke_tests())
    if args.live_production:
        if os.getenv("VARDINAL_ACCEPTANCE_ALLOW_WRITES")!="1":
            raise SystemExit("Refusing production writes. Set VARDINAL_ACCEPTANCE_ALLOW_WRITES=1 after confirming the target project.")
        report["production_services"]=production_service_checks()
    print(json.dumps(report,indent=2,default=str))
    failed=any(x.get("status")=="failed" for x in report["provider_results"]+report["production_services"])
    return 1 if failed else 0

if __name__=="__main__": raise SystemExit(main())
