from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'app' / 'static'


def test_landing_page_declares_brand_and_social_assets():
    html = (STATIC / 'landing.html').read_text(encoding='utf-8')
    for token in (
        '/static/favicon.ico', '/static/favicon.svg', '/static/favicon-16x16.png',
        '/static/favicon-32x32.png', '/static/favicon-48x48.png',
        '/static/apple-touch-icon.png', '/static/site.webmanifest',
        'property="og:image"', 'name="twitter:card"',
        '/static/vardinal-social-preview.png', '/static/vardinal-mark.svg',
    ):
        assert token in html
    assert 'brand-symbol">V</span>' not in html


def test_brand_icon_assets_exist_and_have_expected_dimensions():
    expected = {
        'favicon-16x16.png': (16, 16), 'favicon-32x32.png': (32, 32),
        'favicon-48x48.png': (48, 48), 'apple-touch-icon.png': (180, 180),
        'android-chrome-192x192.png': (192, 192),
        'android-chrome-512x512.png': (512, 512),
        'android-chrome-maskable-512x512.png': (512, 512),
        'vardinal-social-preview.png': (1200, 630),
    }
    for name, size in expected.items():
        path = STATIC / name
        assert path.is_file() and path.stat().st_size > 0
        with Image.open(path) as image:
            assert image.size == size
    assert (STATIC / 'favicon.ico').is_file()
    assert (STATIC / 'favicon.svg').is_file()
    assert (STATIC / 'vardinal-mark.svg').is_file()
    assert (STATIC / 'site.webmanifest').is_file()
