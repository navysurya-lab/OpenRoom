"""Real MPD integration. Set OPENROOM_TEST_MPD to enable it."""
import os
import shutil
import socket
import struct
import sys
import subprocess
import time
import wave

import pytest
from fastapi.testclient import TestClient

from core import main

MPD = os.getenv("OPENROOM_TEST_MPD")
pytestmark = pytest.mark.skipif(not MPD or not shutil.which("ffmpeg"), reason="Requires MPD and FFmpeg")

def during(seconds, predicate):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(0.03)
    raise AssertionError("Condition not reached")

def test_real_gapless_pcm_and_controls(tmp_path, monkeypatch):
    music = tmp_path / "music"
    music.mkdir()
    (tmp_path / "lists").mkdir()
    expected = b""
    for index in (0, 1):
        pcm = b"".join(struct.pack("<hh", (i*13+index*997)%18000-9000, (i*19+index*113)%16000-8000) for i in range(44100*2))
        expected += pcm
        wav_path = tmp_path / "source.wav"
        with wave.open(str(wav_path), "wb") as wav:
            wav.setparams((2,2,44100,0,"NONE",""))
            wav.writeframes(pcm)
        subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-i",str(wav_path),
                        "-metadata",f"title={("Opener", "Closer")[index]}","-metadata","album=Test Album","-metadata",
                        "artist=OpenRoom test fixture",str(music / f"{index}.flac")],check=True)
    cover = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108000000003a7e9b550000000a49444154789c636000000002000148afa4710000000049454e44ae426082")
    (music / "cover.png").write_bytes(cover)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1",0))
        port = probe.getsockname()[1]
    capture = tmp_path / "capture.pcm"
    sink = tmp_path / "sink.py"
    sink.write_text("""import sys, time
with open(sys.argv[1], 'ab', buffering=0) as output:
    while chunk := sys.stdin.buffer.read(4096):
        output.write(chunk)
        time.sleep(0.012)
""")
    conf = tmp_path / "mpd.conf"
    conf.write_text(f"""
music_directory "{music}"
playlist_directory "{tmp_path / 'lists'}"
db_file "{tmp_path / 'mpd.db'}"
bind_to_address "127.0.0.1"
port "{port}"
zeroconf_enabled "no"
audio_output {{
    type "pipe"
    name "PCM capture"
    command "{sys.executable} {sink} {capture}"
    mixer_type "none"
}}
""")
    daemon = subprocess.Popen([MPD,"--no-daemon",str(conf)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        monkeypatch.setattr(main,"zones",{"main":{"name":"Test lab","host":"127.0.0.1","port":port}})
        monkeypatch.setattr(main,"db_path",tmp_path / "app.sqlite3")
        client=TestClient(main.app)
        state=lambda: client.get("/api/main/state")
        def action(command, **params):
            result=client.post("/api/main/action",json={"action":command,**params})
            assert result.is_success,result.text
        during(4,lambda:state().is_success)
        action("scan")
        def songs():
            result=client.get("/api/main/library")
            return result.json() if result.is_success and len(result.json())==2 else None
        tracks=during(5,songs)
        assert {track["title"] for track in tracks}=={"Opener","Closer"}
        assert len(client.get("/api/main/library?q=Closer").json())==1
        assert client.get("/api/main/art",params={"uri":"0.flac"}).content==cover
        action("favorite",uri="0.flac")
        assert next(track for track in songs() if track["uri"]=="0.flac")["favorite"]
        action("play",uris=["0.flac","1.flac"])
        during(3,lambda:state().json()["status"].get("audio")=="44100:16:2")
        assert state().json()["verified"] is False
        during(8,lambda:capture.exists() and capture.stat().st_size>=len(expected))
        during(3,lambda:state().json()["status"]["state"]=="stop")
        assert capture.read_bytes()==expected
        action("save_playlist",name="Test queue")
        assert client.get("/api/main/playlists").json()[0]["playlist"]=="Test queue"
        action("clear")
        action("load_playlist",name="Test queue")
        action("play",id=int(state().json()["queue"][0]["id"]))
        action("pause")
        assert state().json()["status"]["state"]=="pause"
        action("seek",value=1)
        action("resume")
        assert state().json()["status"]["state"]=="play"
        action("stop")
    finally:
        daemon.terminate()
        daemon.wait(timeout=5)
