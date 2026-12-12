from app.regional_identity import detect_regional_identity


def test_untrusted_country_header_is_not_used(monkeypatch):
    monkeypatch.delenv("VARDINAL_TRUST_EDGE_COUNTRY_HEADERS", raising=False)
    result = detect_regional_identity({"cf-ipcountry": "NG", "accept-language": "en-NG,en;q=0.9"})
    assert result["status"] == "unconfirmed"
    assert result["country_code"] is None
    assert result["citizenship_inferred"] is False
    assert result["billing_jurisdiction_established"] is False


def test_trusted_edge_country_is_recorded(monkeypatch):
    monkeypatch.setenv("VARDINAL_TRUST_EDGE_COUNTRY_HEADERS", "true")
    result = detect_regional_identity({"cf-ipcountry": "ng"})
    assert result["status"] == "confirmed"
    assert result["country_code"] == "NG"
    assert result["user_editable"] is False
    assert result["confidence"] == 0.95


def test_invalid_and_unknown_edge_country_stays_unconfirmed(monkeypatch):
    monkeypatch.setenv("VARDINAL_TRUST_EDGE_COUNTRY_HEADERS", "true")
    for value in ("XX", "ZZZ", "1A", ""):
        result = detect_regional_identity({"cf-ipcountry": value})
        assert result["status"] == "unconfirmed"
        assert result["country_code"] is None


def test_product_html_surfaces_load_monochrome_override():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    pages = list((root / "app" / "templates").glob("*.html")) + [root / "app" / "static" / "landing.html"]
    assert pages
    for page in pages:
        assert "monochrome.css" in page.read_text(), page.name


def test_regional_identity_endpoint_is_read_only():
    from app.auth_api import router
    route = next(r for r in router.routes if getattr(r, "path", "") == "/api/v16/regional-identity")
    assert route.methods == {"GET"}
