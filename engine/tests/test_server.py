"""Tests for the dashboard<->engine conversion in server.py.

These don't need FastAPI installed — to_engine_profile / dashboard_coherence
live at module level and only touch the engine core.
"""

import pytest

from persona import devices, validate
from persona.server import to_engine_profile, dashboard_coherence


BASE = {
    "id": "abc123",
    "name": "Test",
    "os": "Windows",
    "screen": "1920x1080",
    "cores": 8,
    "memory": 16,
    "webglRenderer": "ANGLE (NVIDIA GeForce RTX 3060 Direct3D11)",
    "locale": "en-US",
    "timezone": "America/New_York",
    "browserVersion": "128.0.0.0",
    "userAgent": "Mozilla/5.0 test",
}


def test_converts_os_and_screen():
    fp = to_engine_profile(BASE).fingerprint
    assert fp.os == "windows"
    assert (fp.screen_width, fp.screen_height) == (1920, 1080)
    assert fp.viewport_height < fp.screen_height


def test_maps_gpu_to_real_engine_string():
    fp = to_engine_profile(BASE).fingerprint
    assert "RTX 3060" in fp.webgl_renderer
    assert fp.webgl_vendor.startswith("Google Inc.")


def test_converted_profile_is_coherent():
    # A well-formed dashboard profile must produce a launchable, valid fingerprint.
    assert validate(to_engine_profile(BASE).fingerprint) == []
    assert dashboard_coherence(BASE) == []


def test_proxy_is_converted():
    d = dict(BASE, proxy={"type": "SOCKS5", "host": "h.proxy.io", "port": "1080",
                          "user": "u", "pass": "p", "country": "US"})
    prof = to_engine_profile(d)
    assert prof.proxy is not None
    assert prof.proxy.server == "socks5://h.proxy.io:1080"
    assert prof.proxy.username == "u"


def test_mac_hardware_write_checks_preserve_old_profiles(tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from persona.server import TOKEN_HEADER, create_app

    app = create_app(str(tmp_path), start_scheduler=False)
    with TestClient(app, base_url="http://localhost") as client:
        client.headers[TOKEN_HEADER] = client.get("/api/token").json()["token"]
        valid = dict(BASE, os="macOS", webglRenderer=devices.WEBGL["macos"][0][1])
        invalid = dict(valid, memory=32)
        assert client.post("/api/profiles", json=invalid).status_code == 400
        assert client.post("/api/profiles/batch", json={"profiles": [valid, invalid]}).status_code == 400
        assert client.get("/api/profiles").json() == []
        created = client.post("/api/profiles", json=valid)
        assert created.status_code == 200
        pid = created.json()["id"]
        assert client.put(f"/api/profiles/{pid}", json=invalid).status_code == 400
        assert client.post("/api/profiles/bulk", json={"ids": [pid], "patch": {"memory": 32}}).status_code == 400
        assert client.get("/api/profiles").json()[0]["memory"] == 16
        legacy = dict(valid, id="legacy", webglRenderer=devices.WEBGL["macos"][2][1], memory=32)
        assert client.post("/api/profiles", json=legacy).status_code == 200
        renamed = client.put("/api/profiles/legacy", json=dict(legacy, name="Renamed"))
        assert renamed.status_code == 200
        assert renamed.json()["memory"] == 32


def test_validate_tolerates_missing_id():
    d = {k: v for k, v in BASE.items() if k != "id"}
    # should not raise even without an id (used by the /validate endpoint)
    assert isinstance(dashboard_coherence(d), list)


def test_legacy_dashboard_gpu_labels_become_real_renderer_strings():
    # Labels older dashboards wrote are not what any Chrome reports.
    d = dict(BASE, webglRenderer="ANGLE (NVIDIA GeForce RTX 3060 Direct3D11)",
             webglVendor="Google Inc. (NVIDIA)")
    fp = to_engine_profile(d).fingerprint
    assert fp.webgl_renderer == "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)"
    mac = dict(BASE, os="macOS", webglRenderer="ANGLE (Apple M1, OpenGL 4.1)",
               webglVendor="Google Inc. (NVIDIA)")      # stale vendor from an OS switch
    fp = to_engine_profile(mac).fingerprint
    assert fp.webgl_renderer.startswith("ANGLE (Apple, ANGLE Metal Renderer: Apple M1")
    assert fp.webgl_vendor == "Google Inc. (Apple)"
