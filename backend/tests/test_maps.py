import pytest
from fastapi.testclient import TestClient

from app import maps
from app.main import app


def test_rejects_non_google_hosts(monkeypatch):
    monkeypatch.setattr(maps, "_location", lambda u: pytest.fail("không được gọi mạng"))
    for url in ["http://maps.app.goo.gl/x", "https://evil.com/x", "https://maps.app.goo.gl.evil.com/x", "https://127.0.0.1/x", "https://www.google.com:8443/x"]:
        with pytest.raises(maps.MapsLinkError):
            maps.resolve(url)


def test_follows_redirect_to_full_link(monkeypatch):
    hops = {
        "maps.app.goo.gl": (302, "https://www.google.com/maps/place/X/@21.02,105.76,17z/data=!3d21.0203!4d105.7639"),
        "www.google.com": (200, None),
    }
    monkeypatch.setattr(maps, "_location", lambda u: hops[u.hostname])
    assert maps.resolve("https://maps.app.goo.gl/abc").endswith("!3d21.0203!4d105.7639")


def test_redirect_off_google_is_blocked(monkeypatch):
    monkeypatch.setattr(maps, "_location", lambda u: (302, "https://169.254.169.254/latest"))
    with pytest.raises(maps.MapsLinkError):
        maps.resolve("https://maps.app.goo.gl/abc")


def test_endpoint_requires_login():
    assert TestClient(app).get("/api/maps/resolve", params={"url": "https://maps.app.goo.gl/a"}).status_code == 401
