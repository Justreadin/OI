import importlib, sys, types
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))

# The router contracts are tested without requiring Firebase credentials or a
# live Firestore SDK. Authentication dependencies are injected as placeholders.
auth_stub=types.ModuleType("app.routers.auth")
def dependency(): return None
auth_stub.get_active_principal=dependency
auth_stub.get_db=dependency
sys.modules.setdefault("app.routers.auth",auth_stub)

def _paths(module_name):
    module=importlib.import_module(module_name)
    return {(method,route.path) for route in module.router.routes for method in getattr(route,"methods",set())}

def test_briefings_router_has_clean_api_contract():
    paths=_paths("app.routers.briefings")
    assert ("GET","/api/briefings") in paths
    assert ("GET","/api/briefings/summary") in paths
    assert not any("/v16" in path or "/v17" in path for _,path in paths)

def test_application_studio_exposes_seven_workspace_contract():
    paths=_paths("app.routers.application_studio")
    assert ("GET","/api/applications/{application_id}/studio") in paths
    assert ("POST","/api/applications/{application_id}/plan") in paths
    assert ("PUT","/api/applications/{application_id}/materials") in paths
    assert ("POST","/api/applications/{application_id}/authorisations") in paths
    assert ("GET","/api/applications/{application_id}/submission-history") in paths

def test_independent_work_items_and_correspondence_are_separate():
    work=_paths("app.routers.work_items")
    corr=_paths("app.routers.correspondence")
    assert ("POST","/api/work-items") in work
    assert ("POST","/api/work-items/{work_item_id}/associate") in work
    assert ("POST","/api/correspondence") in corr
    assert ("POST","/api/correspondence/{correspondence_id}/associate/{application_id}") in corr

def test_standalone_application_intelligence_api_exists():
    paths=_paths("app.routers.application_intelligence")
    assert ("POST","/api/application-intelligence/plan") in paths
    assert ("POST","/api/application-intelligence/resolve-destination") in paths

def test_studio_connects_to_profile_evidence_and_cover_letter_only_generation():
    paths=_paths("app.routers.application_studio")
    assert ("GET","/api/applications/{application_id}/materials/cv-variants") in paths
    assert ("POST","/api/applications/{application_id}/cover-letter/draft") in paths
    assert ("PUT","/api/applications/{application_id}/cover-letter/draft") in paths
    assert ("PUT","/api/applications/{application_id}/materials") in paths
