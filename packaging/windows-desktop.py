"""Start the managed Windows Core and its private MPD instance."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from threading import Thread

from launch import main as run_core
from mpd import MPDClient
from core.addons import buffer_size, write_buffer
from core.configuration import config_path, read_config, write_config

def mpd_path(path):
    text = path.as_posix()
    if any(char in text for char in '"\r\n'):
        raise ValueError("MPD paths cannot contain quotes or line breaks")
    return '"' + text + '"'

def watch_stop_event(server):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenEventW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.OpenEventW.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    event = kernel.OpenEventW(0x00100000, False, r"Local\OpenRoom.Desktop.Stop.v1")
    if not event:
        return

    def wait():
        try:
            if kernel.WaitForSingleObject(event, 0xFFFFFFFF) == 0:
                server.should_exit = True
        finally:
            kernel.CloseHandle(event)

    Thread(target=wait, daemon=True).start()

def run_desktop():
    root = Path(__file__).resolve().parent
    data = Path(os.environ["LOCALAPPDATA"]) / "OpenRoom"
    data.mkdir(parents=True, exist_ok=True)
    settings = config_path("desktop")
    if os.getenv("OPENROOM_DESKTOP_MUSIC"):
        music = Path(os.environ["OPENROOM_DESKTOP_MUSIC"])
        if not music.is_dir():
            raise ValueError("The selected music folder is unavailable")
        write_config(settings, {"music": str(music)})
    if os.getenv("OPENROOM_ZONES") or (read_config(config_path("zones")) or {}).get("zones"):
        run_core(watch_stop_event)
        return
    desktop = read_config(settings)
    if desktop is None:
        desktop = json.loads((data / "desktop.json").read_text(encoding="utf-8"))
        write_config(settings, desktop)
    music = Path(desktop["music"])
    if not music.is_dir():
        raise ValueError("The configured music folder is unavailable. Run Launch.exe --choose-music.")
    buffer_file = config_path("playback")
    if not buffer_file.exists() and (data / "mpd-audio-buffer").exists():
        write_buffer(buffer_file, buffer_size(data / "mpd-audio-buffer"))
    os.environ["OPENROOM_BUFFER_FILE"] = str(buffer_file)
    playlists = data / "mpd-playlists"
    playlists.mkdir(exist_ok=True)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        mpd_port = probe.getsockname()[1]
    conf = data / "managed-mpd.conf"
    conf.write_text(f'''music_directory {mpd_path(music)}
playlist_directory {mpd_path(playlists)}
db_file {mpd_path(data / "mpd.db")}
state_file {mpd_path(data / "mpd-state")}
bind_to_address "127.0.0.1"
port "{mpd_port}"
zeroconf_enabled "no"
audio_buffer_size "{buffer_size(buffer_file)} MB"
audio_output {{
    type "wasapi"
    name "Windows audio"
    mixer_type "software"
}}
''', encoding="utf-8")
    with (data / "mpd.log").open("w", encoding="utf-8") as log:
        child = subprocess.Popen([str(root / "mpd" / "mpd.exe"), "--no-daemon", "--stderr", str(conf)],
                                 stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if child.poll() is not None:
                    raise RuntimeError("MPD exited at startup. See mpd.log.")
                try:
                    with socket.create_connection(("127.0.0.1", mpd_port), timeout=0.4) as sock:
                        if sock.recv(128).startswith(b"OK MPD "):
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("MPD did not respond. See mpd.log.")
            client = MPDClient()
            client.timeout = 3
            try:
                client.connect("127.0.0.1", mpd_port)
                client.update()
            finally:
                client.disconnect()
            os.environ["OPENROOM_ZONES"] = json.dumps({"main": {
                "name": "Windows audio", "host": "127.0.0.1", "port": mpd_port}})
            run_core(watch_stop_event)
        finally:
            if child.poll() is None:
                client = MPDClient()
                client.timeout = 0.5
                try:
                    client.connect("127.0.0.1", mpd_port)
                    client.kill()
                except Exception:
                    # A successful MPD shutdown can itself close the session.
                    pass
                finally:
                    client.disconnect()
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    child.terminate()
                    child.wait(timeout=1)

if __name__ == "__main__":
    logfile = Path(os.environ["LOCALAPPDATA"]) / "OpenRoom" / "desktop.log"
    logfile.parent.mkdir(parents=True, exist_ok=True)
    with logfile.open("w", encoding="utf-8") as trace:
        sys.stdout = sys.stderr = trace
        try:
            run_desktop()
        except Exception:
            import traceback
            traceback.print_exc()
            sys.exit(1)
