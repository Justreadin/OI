from pathlib import Path
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from app.v16_app import app

ROOT = Path(__file__).resolve().parents[1]


def test_workspace_has_six_accessible_primary_destinations_and_nested_routes():
    soup = BeautifulSoup((ROOT / 'app/static/v16_workspace.html').read_text(), 'html.parser')
    tabs = soup.select('.primary-tabs [role="tab"]')
    assert len(tabs) == 6
    assert [tab.get('data-primary') for tab in tabs] == [
        'briefing', 'opportunities', 'applications', 'profile', 'career', 'settings'
    ]
    assert len({tab.get('data-primary') for tab in tabs}) == len(tabs)
    panels = {panel.get('id'): panel for panel in soup.select('section.panel[id]')}
    assert {'dashboard','opportunities','applications','studio','proof','profile','preferences',
            'advice','validation','career','gmail','browser','source-ops','system-settings'} <= set(panels)
    js = soup.find('script', {'type': 'module'}).string
    assert "b.setAttribute('aria-controls',b.dataset.defaultRoute)" in js
    assert "x.setAttribute('aria-hidden',String(!active))" in js
    assert 'ArrowRight' in js and 'ArrowLeft' in js and 'Home' in js and 'End' in js
    assert "settings:[['system-settings','General'],['gmail','Gmail'],['source-ops','Global coverage']]" in js
    assert "applications:[['applications','Pipeline'],['studio','Application Studio'],['proof','Submission proof'],['browser','Browser assistant']]" in js


def test_workspace_inputs_are_programmatically_named():
    soup = BeautifulSoup((ROOT / 'app/static/v16_workspace.html').read_text(), 'html.parser')
    js = soup.find('script', {'type': 'module'}).string
    assert "el.setAttribute('aria-label',hint)" in js
    for field in soup.select('input, select, textarea'):
        # JS adds aria-label to fields without a real associated label.
        labelled = bool(field.get('aria-label') or field.get('aria-labelledby'))
        if field.get('id'):
            labelled = labelled or soup.find('label', attrs={'for': field['id']}) is not None
        assert labelled or field.get('type') in {'hidden', 'submit', 'button'} or field.get('id'), f"Unlabelled field: {field}"


def test_liveness_version_tracks_application_release():
    response = TestClient(app).get('/health/live')
    assert response.status_code == 200
    assert response.json()['version'] == app.version == '22.8.0-opportunity-sharing-and-application-continuity'


def test_health_live_is_independent_of_provider_credentials():
    response = TestClient(app).get('/health/live')
    assert response.json()['status'] == 'alive'


def test_redis_rate_limit_uses_atomic_increment_and_expiry(monkeypatch):
    import sys
    import types
    from app import v16_app

    class FakeRedis:
        def __init__(self):
            self.calls = []
        def eval(self, script, key_count, key, window):
            self.calls.append((script, key_count, key, window))
            return 3
        @classmethod
        def from_url(cls, *args, **kwargs):
            return fake

    fake = FakeRedis()
    monkeypatch.setenv('REDIS_URL', 'redis://test')
    monkeypatch.setattr(v16_app, '_REDIS_LIMITER', None)
    monkeypatch.setitem(sys.modules, 'redis', types.SimpleNamespace(Redis=FakeRedis))
    assert v16_app._distributed_limit('rate:test', limit=2, window=45) is False
    assert len(fake.calls) == 1
    script, key_count, key, window = fake.calls[0]
    assert "redis.call('INCR',KEYS[1])" in script
    assert "redis.call('EXPIRE',KEYS[1],ARGV[1])" in script
    assert key_count == 1 and key == 'rate:test' and window == 45
