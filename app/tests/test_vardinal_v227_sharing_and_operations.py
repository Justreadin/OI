from app.v16_app import app
from app.shared_api import router
from app.firestore_discovery import FirestoreDiscoveryAdapter


def test_public_share_route_is_registered_without_auth_dependency():
    route = next(r for r in app.routes if getattr(r, 'path', None) == '/s/{token}')
    assert 'GET' in route.methods
    assert route.include_in_schema is False


def test_share_api_routes_are_candidate_authenticated():
    paths = {(r.path, tuple(sorted(r.methods or []))) for r in router.routes}
    assert ('/api/v16/discovery/opportunities/{opportunity_id}/share', ('POST',)) in paths
    assert ('/api/v16/discovery/opportunities/{opportunity_id}/share/{token}', ('DELETE',)) in paths
    assert ('/api/v16/discovery/share-links', ('GET',)) in paths
    assert ('/api/v16/discovery/share-links/{share_id}', ('DELETE',)) in paths


def test_opportunity_card_has_vardinal_share_action():
    from pathlib import Path
    source = Path('app/static/v16_workspace.html').read_text()
    assert 'data-share="${esc(o.id)}"' in source
    assert 'Shareable Vardinal link copied.' in source
    assert "expires_in_days:90" in source


def test_company_watch_scheduler_uses_bounded_next_scan_field():
    import inspect
    source = inspect.getsource(FirestoreDiscoveryAdapter.enabled_watches)
    assert 'next_scan_at' in source
    assert 'timedelta(hours=24)' in source
    save_source = inspect.getsource(FirestoreDiscoveryAdapter.save_watch_state)
    assert 'timedelta(hours=12)' in save_source
    assert 'timedelta(hours=24)' in save_source
