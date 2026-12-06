import json
import math
import os
import struct
import subprocess
import wave

import pytest

from core.camilla import configuration
from core.main import Calibration

CAMILLA = os.getenv("OPENROOM_TEST_CAMILLA")
pytestmark = pytest.mark.skipif(not CAMILLA, reason="Requires CamillaDSP 4.1")

def test_camilla_filters_processed_samples(tmp_path):
    rate = 48000
    profile = Calibration(rate=rate, left_delay=1, left_invert=True,
                          filters=[{"channel":"Left","type":"PK","frequency":1000,"gain":-6,"q":2}])
    impulse_path = tmp_path / "identity.wav"
    with wave.open(str(impulse_path), "wb") as impulse:
        impulse.setparams((1,2,rate,0,"NONE",""))
        impulse.writeframes(struct.pack("<h",32767))
    cfg = configuration(profile,
                        {"type":"Stdin","channels":2,"format":"F32_LE"},
                        {"type":"Stdout","channels":2,"format":"F32_LE"},
                        {"right": (impulse_path, 0)})
    path = tmp_path / "test.json"
    path.write_text(json.dumps(cfg))
    samples = [0.2*math.sin(2*math.pi*1000*i/rate) for i in range(rate)]
    payload = b"".join(struct.pack("<ff",sample,sample) for sample in samples)
    out = subprocess.run([CAMILLA,str(path)], input=payload,capture_output=True,check=True,timeout=8)
    frames = list(struct.iter_unpack("<ff",out.stdout))
    assert len(frames) >= rate
    for index in range(5000, min(len(frames), rate), 49):
        assert frames[index][0] == pytest.approx(-samples[index]*10**(-6/20), abs=0.00004)
        assert frames[index][1] == pytest.approx(samples[index]*32767/32768, abs=0.00004)
