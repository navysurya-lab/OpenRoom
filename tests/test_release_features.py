from importlib.util import module_from_spec, spec_from_file_location
import hashlib
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zipfile import ZipFile

from fastapi.testclient import TestClient
import pytest

from core import main, tidal


def test_tidal_catalog_contract(monkeypatch):
    monkeypatch.setenv("TIDAL_CLIENT_ID", "test-client")
    monkeypatch.setenv("TIDAL_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("TIDAL_COUNTRY_CODE", "ID")
    monkeypatch.setattr(tidal, "cached_token", None)
    requests = []

    def response(request):
        requests.append(request)
        if request.get_method() == "POST":
            assert request.data == b"grant_type=client_credentials"
            return {"access_token": "sensitive", "expires_in": 60}
        params = parse_qs(urlparse(request.full_url).query)
        assert params["filter[query]"] == ["An artist"]
        assert params["countryCode"] == ["ID"]
        assert request.get_header("Authorization") == "Bearer sensitive"
        return {"data": [{"relationships": {"tracks": {"data": [{"type": "tracks", "id": "1"}]}}}],
                "included": [{"type": "tracks", "id": "1", "attributes": {"title": "A track"},
                              "relationships": {"artists": {"data": [{"type": "artists", "id": "2"}]}}},
                             {"type": "artists", "id": "2", "attributes": {"name": "An artist"}}]}

    monkeypatch.setattr(tidal, "read_json", response)
    client = TestClient(main.app)
    result = client.get("/api/tidal/search", params={"q": "An artist"})
    assert result.json() == {"results": [{"id": "1", "type": "tracks", "title": "A track", "artists": ["An artist"]}]}
    assert result.headers["cache-control"] == "no-store"
    assert "sensitive" not in result.text
    assert client.get("/api/tidal/search", params={"q": "An artist"}).is_success
    assert [request.get_method() for request in requests] == ["POST", "GET", "GET"]


def test_addons_and_buffer(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROOM_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setattr(main, "db_path", tmp_path / "database.sqlite3")
    monkeypatch.setenv("OPENROOM_RADIO_STATIONS", '[{"name":"Radio","url":"https://example.invalid/stream"}]')
    monkeypatch.setenv("OPENROOM_BUFFER_FILE", str(tmp_path / "buffer"))
    client = TestClient(main.app)
    assert client.get("/api/addons/radio/stations").status_code == 404
    assert client.put("/api/addons/radio", json={"enabled": True}).is_success
    assert client.get("/api/addons/radio/stations").json() == [{"id": 0, "name": "Radio"}]
    assert client.get("/api/settings/stream-buffer").json() == {"managed": True, "mib": 4}
    assert client.put("/api/settings/stream-buffer", json={"mib": 16}).json()["restartRequired"]
    assert client.get("/api/settings/stream-buffer").json()["mib"] == 16
    assert client.put("/api/settings/stream-buffer", json={"mib": 99}).status_code == 422


@pytest.fixture
def updater():
    source = Path(__file__).resolve().parents[1] / "packaging/updater.py"
    spec = spec_from_file_location("openroom_updater", source)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_updater_preserves_root_and_backup(updater, tmp_path):
    install = tmp_path / "OpenRoom"
    install.mkdir()
    (install / "VERSION").write_text("0.3.0")
    (install / "Launch.exe").write_bytes(b"previous")
    (install / "personal.txt").write_text("keep me")
    package = tmp_path / "payload.zip"
    with ZipFile(package, "w") as archive:
        for item in updater.REQUIRED:
            archive.writestr("OpenRoom/" + item, "0.4.0" if item == "VERSION" else "updated")
    updater.PAYLOAD_SHA256 = hashlib.sha256(package.read_bytes()).hexdigest()
    backup = updater.apply_update(install, package, lambda: None)
    assert (backup / "Launch.exe").read_bytes() == b"previous"
    assert (install / "Launch.exe").read_bytes() == b"updated"
    assert (install / "personal.txt").read_text() == "keep me"
    with pytest.raises(ValueError, match="already"):
        updater.apply_update(install, package, lambda: None)


def test_updater_rejects_archive_traversal(updater, tmp_path):
    install = tmp_path / "OpenRoom"
    install.mkdir()
    (install / "VERSION").write_text("0.3.0")
    (install / "Launch.exe").touch()
    package = tmp_path / "payload.zip"
    with ZipFile(package, "w") as archive:
        archive.writestr("OpenRoom/../outside.txt", "bad")
    updater.PAYLOAD_SHA256 = hashlib.sha256(package.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="invalid path"):
        updater.apply_update(install, package, lambda: None)
    assert (install / "Launch.exe").exists()
    assert not (tmp_path / "outside.txt").exists()


def test_registry_failure_rolls_back_install_and_update(updater, tmp_path):
    package = tmp_path / "payload.zip"
    with ZipFile(package, "w") as archive:
        for item in updater.REQUIRED:
            archive.writestr("OpenRoom/" + item, "0.5.0" if item == "VERSION" else "updated")
    updater.PAYLOAD_SHA256 = hashlib.sha256(package.read_bytes()).hexdigest()
    root = tmp_path / "OpenRoom"

    def registry_failure(root):
        assert (root / "VERSION").read_text() == "0.5.0"
        raise PermissionError("Registry unavailable")

    with pytest.raises(PermissionError):
        updater.install_release(root, package, registry_failure)
    assert not root.exists()

    root.mkdir()
    with pytest.raises(PermissionError):
        updater.install_release(root, package, registry_failure)
    assert list(root.iterdir()) == []

    (root / "Launch.exe").write_bytes(b"old")
    (root / "VERSION").write_text("0.4.0")
    with pytest.raises(PermissionError):
        updater.apply_update(root, package, lambda: None, registry_failure)
    assert (root / "Launch.exe").read_bytes() == b"old"
    assert (root / "VERSION").read_text() == "0.4.0"

    with pytest.raises(ValueError, match="new or empty"):
        updater.install_release(root, package, registry_failure)


def test_tidal_account_authorizes_with_pkce_and_disconnects(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROOM_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(tidal, "authorization", None)
    monkeypatch.setattr(tidal, "account_error", None)
    monkeypatch.setattr(tidal, "account_access_token", None)
    monkeypatch.setattr(tidal, "account_expiry", 0.0)
    monkeypatch.setattr(tidal.webbrowser, "open", lambda url: False)
    requests = []

    def token_reply(request):
        requests.append(parse_qs(request.data.decode()))
        return {"access_token": "test-access", "refresh_token": "test-refresh", "expires_in": 3600}

    monkeypatch.setattr(tidal, "read_json", token_reply)
    origin = "http://127.0.0.1:8765"
    client = TestClient(main.app, base_url=origin, client=("127.0.0.1", 5000))
    headers = {"Origin": origin}
    start = client.post("/api/tidal/account/connect", json={}, headers=headers)
    params = parse_qs(urlparse(start.json()["url"]).query)
    assert params["scope"] == ["collection.read"]
    assert params["code_challenge_method"] == ["S256"]
    assert client.get("/api/tidal/account/callback?state=wrong&code=code").status_code == 400
    assert not requests

    callback = client.get("/api/tidal/account/callback", params={"state": params["state"][0], "code": "code"})
    assert "TIDAL is connected" in callback.text
    assert client.get("/api/tidal/account").json()["connected"]
    assert "client_secret" not in requests[0]
    assert "code_verifier" in requests[0]
    assert client.get("/api/tidal/account/callback", params={"state": params["state"][0], "code": "code"}).status_code == 400
    assert client.delete("/api/tidal/account", headers=headers).status_code == 204
    assert not client.get("/api/tidal/account").json()["connected"]
