from pathlib import Path
from bs4 import BeautifulSoup
from app.v16_app import app

ROOT=Path(__file__).resolve().parents[1]

def test_workspace_uses_single_warm_graphite_design_system():
    html=(ROOT/'app/static/v16_workspace.html').read_text()
    soup=BeautifulSoup(html,'html.parser')
    styles=soup.find_all('link',rel='stylesheet')
    assert [x.get('href') for x in styles] == ['/static/workspace.css']
    assert '<style>' not in html
    assert "VardinalUI as UI" in html
    css=(ROOT/'app/static/workspace.css').read_text()
    for token in ('--canvas:#0A0908','--surface:#12100E','--surface-hover:#1A1816','--hairline:rgba(237,231,218,.08)','--text-primary:#EDE7DA','--text-secondary:#8B877F','--text-quiet:#55524D','--brass:#B89B72','scrollbar-gutter:stable','scrollbar-width:thin','EB Garamond','Poppins','JetBrains Mono'):
        assert token in css


def test_dream_company_match_view_exposes_match_and_miss_states():
    html=(ROOT/'app/static/v16_workspace.html').read_text()
    assert 'Matched' in html and 'Expected but not found' in html
    assert 'data-dream-history' in html
    assert 'priority_affects_opportunity_ranking' in html

def test_dream_company_history_endpoint_registered():
    paths={route.path for route in app.routes}
    assert '/api/v17/dream-companies/{company_id}/history' in paths
    assert '/api/v17/dream-companies/{company_id}/matches' in paths

def test_design_system_primitives_cover_accessible_states():
    js=(ROOT/'app/static/design-system.js').read_text()
    for token in ('aria-busy','role="status"','setLoading','setError','setEmpty','setReady'):
        assert token in js

def test_release_version_is_v21_4():
    assert app.version=='22.8.0-opportunity-sharing-and-application-continuity'


def test_landing_auth_and_workspace_are_separate_surfaces():
    landing=(ROOT/'app/static/landing.html').read_text()
    auth=(ROOT/'app/templates/auth.html').read_text()
    workspace=(ROOT/'app/static/v16_workspace.html').read_text()
    assert 'The opportunity market is complex' in landing
    assert 'Your career is a body of' in auth
    assert "next.startsWith('/')&&!next.startsWith('//')&&!next.startsWith('/auth')&&!next.startsWith('/onboarding')?next:'/workspace'" in auth
    assert 'id="evidence-dropzone"' in workspace
    assert 'function pathForRoute' in workspace
    paths={route.path for route in app.routes}
    assert {'/','/workspace','/auth'} <= paths


def test_v21_3_navigation_preserves_functional_panels_behind_six_primary_tabs():
    html=(ROOT/'app/static/v16_workspace.html').read_text()
    soup=BeautifulSoup(html,'html.parser')
    tabs=soup.select('.primary-tabs [role="tab"]')
    panels=soup.select('section.panel')
    assert len(tabs)==6
    assert len(panels)==14
    assert {t.get('data-primary') for t in tabs} == {'briefing','opportunities','applications','profile','career','settings'}
    assert {'dashboard','opportunities','applications','studio','proof','profile','preferences','advice','validation','career','gmail','browser','source-ops','system-settings'} == {p.get('id') for p in panels}


def test_v21_4_workspace_route_contract_and_responsive_navigation():
    paths={route.path for route in app.routes}
    assert {'/','/auth','/workspace','/briefing','/opportunities','/applications','/applications/{application_id}/studio','/profile','/career','/settings/gmail'} <= paths
    html=(ROOT/'app/static/v16_workspace.html').read_text()
    soup=BeautifulSoup(html,'html.parser')
    assert len(soup.select('.primary-tabs [role="tab"]')) == 6
    assert soup.select_one('.workspace-sidebar') and soup.select_one('.workspace-main')
    assert len(soup.select('.primary-tabs .nav-icon svg')) == 6
    assert soup.select_one('#evidence-dropzone')
    css=(ROOT/'app/static/workspace.css').read_text()
    for token in ('--sidebar-width:260px','height:44px','@media(max-width:820px)','safe-area-inset-bottom','upload-progress','studio-focus','scrollbar-gutter:stable'):
        assert token in css


def test_workspace_auth_preserves_safe_deep_link_return_path():
    workspace=(ROOT/'app/static/v16_workspace.html').read_text()
    auth=(ROOT/'app/templates/auth.html').read_text()
    assert "encodeURIComponent(location.pathname+location.search)" in workspace
    assert "next.startsWith('/')&&!next.startsWith('//')" in auth
    assert "onAuthStateChanged(auth,user=>{if(firstAuthState)" in auth
