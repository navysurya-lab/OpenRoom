import io
import math
import wave

import pytest
from fastapi.testclient import TestClient

from core import main
from core.dsp import Filter, analysis, coefficients

@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROOM_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setattr(main, "db_path", tmp_path / "library.sqlite3")
    return TestClient(main.app)

def test_channel_cascade_and_complex_response():
    row = Filter(channel="Left", type="PK", frequency=1000, gain=6, q=1)
    data = analysis([row, row], 48000, [1, -2])
    assert data["peakBoost"] == 13
    assert max(data["left"]) == pytest.approx(13, abs=0.01)
    assert set(data["right"]) == {-2}
    impulse = Filter(channel="Right", type="AP", frequency=10000)
    data = analysis([impulse], 48000, [0, 0])
    assert max(map(abs, data["right"])) < 1e-8

@pytest.mark.parametrize("kind,gain", [("LS", 5), ("HS", -4)])
def test_shelf_at_transition(kind, gain):
    row = Filter(channel="Stereo", type=kind, frequency=1500, gain=gain, q=0.707)
    b, a = coefficients(row, 48000)
    z = complex(math.cos(math.pi/16), -math.sin(math.pi/16))
    value = sum(coef*z**i for i, coef in enumerate(b)) / sum(coef*z**i for i, coef in enumerate(a))
    assert 20*math.log10(abs(value)) == pytest.approx(gain/2)

def test_import_reports_unsupported_and_invalid_filters(web):
    result = web.post("/api/calibration/preview", json={"channel":"Left","text":
        "Filter 1: ON PK Fc 50 Hz Gain -4 dB Q 2\nFilter 2: ON LS Fc 80 Hz Gain 2 dB\nFilter 3: ON AP Fc 30000 Hz"}).json()
    assert len(result["filters"]) == 1
    assert result["filters"][0]["channel"] == "Left"
    assert len(result["errors"]) == 2

def test_profiles_and_same_origin(web):
    profile = {"filters":[{"channel":"Stereo","type":"PK","frequency":800,"gain":-3,"q":2}]}
    assert web.put("/api/profiles/Room", json=profile, headers={"origin":"https://other.invalid"}).status_code == 403
    assert web.put("/api/profiles/Room", json=profile).status_code == 200
    assert web.get("/api/profiles").json()[0]["filters"][0]["gain"] == -3
    assert web.delete("/api/profiles/Room").status_code == 200
    assert web.get("/api/profiles").json() == []

def test_wav_validation(web):
    data = io.BytesIO()
    with wave.open(data,"wb") as wav:
        wav.setparams((2,2,48000,0,"NONE",""))
        wav.writeframes(b"\x00"*192)
    body = data.getvalue()
    result = web.post("/api/calibration/fir", content=body)
    assert result.json() == {"channels":2,"frames":48,"rate":48000,"bits":16,"duration_ms":1}
    assert web.post("/api/calibration/fir",content=body[:-1]).status_code == 422

def test_bad_local_uri_rejected(web):
    assert web.post("/api/main/action",json={"action":"favorite","uri":"https://example.org/a"}).status_code == 422
