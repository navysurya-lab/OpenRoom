import json
import os
import sqlite3
from contextlib import contextmanager
from io import BytesIO
import wave
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from mpd import MPDClient, MPDError
from pydantic import BaseModel, Field

from .dsp import Filter, analysis, coefficients, parse_filters
from .seating import router as seating_router
from .tidal import load_local_credentials, router as tidal_router
from .configuration import config_path, configuration_lock, read_config, write_config
from .updates import router as updates_router
from .addons import radio_stations, buffer_size, write_buffer

project = Path(__file__).resolve().parents[1]
version_file = project / "VERSION"
app = FastAPI(title="OpenRoom Core", version=version_file.read_text().strip() if version_file.is_file() else "development")
app.include_router(seating_router)
load_local_credentials()
app.include_router(tidal_router)
app.include_router(updates_router)

@app.get("/api/integrations/groq")
def groq_status():
    return {"configured": bool(os.getenv("GROQ_API_KEY") or (read_config(config_path("groq")) or {}).get("api_key")), "active": False}

zone_override = os.getenv("OPENROOM_ZONES")
zones = (json.loads(zone_override) if zone_override else (read_config(config_path("zones")) or {}).get("zones"))
if zones is None:
    zones = {"main": {"name": "Listening room", "host": "127.0.0.1", "port": 6600}}
db_path = Path(os.getenv("OPENROOM_DB", "openroom.sqlite3"))

@contextmanager
def database():
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS favorites (uri TEXT PRIMARY KEY)")
        db.execute("CREATE TABLE IF NOT EXISTS profiles (name TEXT PRIMARY KEY, body TEXT NOT NULL)")
        yield db

@app.middleware("http")
async def same_origin_writes(request: Request, call_next):
    if request.method in {"POST", "PUT", "DELETE", "PATCH"} and request.headers.get("origin"):
        expected = f"{request.url.scheme}://{request.headers.get('host')}"
        origin = os.getenv("OPENROOM_ORIGIN", expected)
        if request.headers["origin"] != origin:
            return Response("Origin rejected", status_code=403)
    return await call_next(request)

@contextmanager
def player(zone: str):
    if zone not in zones:
        raise HTTPException(404, "Unknown zone")
    config = zones[zone]
    client = MPDClient()
    client.timeout = 4
    try:
        client.connect(config["host"], config.get("port", 6600))
        if config.get("password"):
            client.password(config["password"])
        yield client
    except (OSError, MPDError) as error:
        raise HTTPException(503, f"MPD unavailable or rejected the operation: {error}") from error
    finally:
        client.disconnect()

def radio_enabled():
    with configuration_lock:
        return addon_config().get("radio_enabled") is True


def addon_config():
    path = config_path("addons")
    settings = read_config(path) or {}
    if "radio_enabled" not in settings:
        with database() as db:
            row = db.execute("SELECT value FROM settings WHERE name = 'radio'").fetchone()
        if row:
            settings["radio_enabled"] = row[0] == "1"
            write_config(path, settings)
    return settings

class AddonSetting(BaseModel):
    enabled: bool

@app.get("/api/addons")
def addons():
    return [{"id": "radio", "name": "Internet Radio", "enabled": radio_enabled()}]

@app.put("/api/addons/radio")
def toggle_radio(setting: AddonSetting):
    with configuration_lock:
        settings = addon_config()
        settings["radio_enabled"] = setting.enabled
        write_config(config_path("addons"), settings)
    return {"enabled": setting.enabled}

def available_stations():
    if not radio_enabled():
        raise HTTPException(404, "Internet Radio add-on is disabled")
    return radio_stations()

@app.get("/api/addons/radio/stations")
def stations():
    return [{"id": idx, "name": station["name"]} for idx, station in enumerate(available_stations())]

class Station(BaseModel):
    station: int = Field(ge=0, le=99)

@app.post("/api/{zone}/radio/play")
def play_station(zone: str, selection: Station):
    available = available_stations()
    if selection.station >= len(available):
        raise HTTPException(404, "Station unavailable")
    with player(zone) as client:
        entry = client.addid(available[selection.station]["url"])
        client.playid(entry)
    return {"ok": True}

@app.get("/api/settings/stream-buffer")
def stream_buffer():
    file = os.environ.get("OPENROOM_BUFFER_FILE")
    return {"managed": bool(file), "mib": buffer_size(Path(file)) if file else None}

class StreamBuffer(BaseModel):
    mib: Literal[2, 4, 8, 16, 32]

@app.put("/api/settings/stream-buffer")
def save_stream_buffer(setting: StreamBuffer):
    file = os.environ.get("OPENROOM_BUFFER_FILE")
    if not file:
        raise HTTPException(409, "Set audio_buffer_size in the MPD configuration for this server")
    write_buffer(Path(file), setting.mib)
    return {"mib": setting.mib, "restartRequired": True}

@app.get("/api/zones")
def list_zones():
    return [{"id": key, "name": value["name"]} for key, value in zones.items()]

class ZonePreference(BaseModel):
    zone: str = Field(min_length=1, max_length=100)


@app.get("/api/settings/zone")
def preferred_zone():
    return {"zone": (read_config(config_path("remote")) or {}).get("zone")}


@app.put("/api/settings/zone")
def save_preferred_zone(preference: ZonePreference):
    if preference.zone not in zones:
        raise HTTPException(404, "Unknown zone")
    write_config(config_path("remote"), preference.model_dump())
    return preference


def first(value):
    return value[0] if isinstance(value, list) else value

def song(row):
    uri = row.get("file", "")
    return {
        "uri": uri, "title": first(row.get("title")) or Path(uri).stem,
        "artist": first(row.get("artist")) or "Unknown artist",
        "albumArtist": first(row.get("albumartist") or row.get("artist")) or "Unknown artist",
        "album": first(row.get("album")) or "Unknown album",
        "genre": first(row.get("genre")), "date": first(row.get("date")),
        "track": first(row.get("track")), "disc": first(row.get("disc")),
        "duration": float(row.get("duration", row.get("time", 0))),
        "format": row.get("format"), "id": row.get("id"),
    }

def local_uri(uri):
    if not uri or uri.startswith("/") or "://" in uri or ".." in uri.split("/") or any(x in uri for x in "\r\n\x00"):
        raise HTTPException(422, "Expected an indexed local music path")
    return uri

@app.get("/api/{zone}/library")
def library(zone: str, q: str = Query("", max_length=150)):
    with player(zone) as client:
        rows = client.listallinfo()
    with database() as db:
        favorites = {row[0] for row in db.execute("SELECT uri FROM favorites")}
    tracks = [song(row) for row in rows if "file" in row]
    words = q.casefold().split()
    return [dict(track, favorite=track["uri"] in favorites) for track in tracks if all(
        word in " ".join(str(track[field] or "") for field in ("title", "artist", "albumArtist", "album", "genre", "date", "format")).casefold()
        for word in words
    )]

@app.get("/api/{zone}/art")
def art(zone: str, uri: str):
    with player(zone) as client:
        for command in (client.albumart, client.readpicture):
            try:
                picture = command(local_uri(uri))
            except MPDError:
                continue
            data = picture.get("binary", b"")
            mime = (
                "image/jpeg" if data.startswith(b"\xff\xd8\xff") else
                "image/png" if data.startswith(b"\x89PNG\r\n\x1a\n") else
                "image/webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else None
            )
            if mime and len(data) <= 12_000_000:
                return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})
    raise HTTPException(404, "Artwork unavailable")

def output_telemetry(zone: str):
    path = zones[zone].get("alsa_hw_params")
    if not path:
        return None
    try:
        with Path(path).open() as stream:
            fields = dict(line.strip().split(": ", 1) for line in stream.read(4096).splitlines() if ": " in line)
    except OSError:
        return None
    return {key: fields[key] for key in ("format", "channels", "rate") if key in fields} or None

@app.get("/api/{zone}/state")
def state(zone: str):
    with player(zone) as client:
        status = client.status()
        current = client.currentsong()
        queue = client.playlistinfo()
        outputs = client.outputs()
    return {"status": status, "current": song(current) if current else None,
            "queue": [song(row) for row in queue], "outputs": outputs,
            "alsa": output_telemetry(zone), "verified": False}

class Action(BaseModel):
    action: Literal["play", "pause", "resume", "stop", "next", "previous", "seek", "volume", "random", "repeat", "clear", "add", "remove", "scan", "favorite", "save_playlist", "load_playlist", "delete_playlist"]
    uri: str | None = None
    uris: list[str] = Field(default_factory=list, max_length=1000)
    id: int | None = Field(None, ge=0)
    value: float | None = Field(None, allow_inf_nan=False)
    name: str | None = Field(None, min_length=1, max_length=100, pattern=r"^[^/\\\r\n\x00]+$")

@app.get("/api/{zone}/playlists")
def playlists(zone: str):
    with player(zone) as client:
        return client.listplaylists()

@app.post("/api/{zone}/action")
def control(zone: str, item: Action):
    action = item.action
    if action == "favorite":
        uri = local_uri(item.uri)
        with database() as db:
            if not db.execute("DELETE FROM favorites WHERE uri=?", (uri,)).rowcount:
                db.execute("INSERT INTO favorites VALUES (?)", (uri,))
        return {"ok": True}
    with player(zone) as client:
        if action in {"play", "add"} and (item.uri or item.uris):
            paths = [local_uri(uri) for uri in (item.uris or [item.uri])]
            ids = [client.addid(uri) for uri in paths]
            if action == "play":
                client.playid(ids[0])
        elif action in {"play", "remove"} and item.id is not None:
            (client.playid if action == "play" else client.deleteid)(item.id)
        elif action in {"pause", "resume"}:
            client.pause(int(action == "pause"))
        elif action in {"stop", "next", "previous", "clear", "scan"}:
            commands = {"stop": client.stop, "next": client.next, "previous": client.previous, "clear": client.clear, "scan": client.update}
            commands[action]()
        elif action == "seek" and item.value is not None and item.value >= 0:
            client.seekcur(item.value)
        elif action == "volume" and item.value is not None and 0 <= item.value <= 100:
            client.setvol(int(item.value))
        elif action in {"random", "repeat"} and item.value in (0, 1):
            (client.random if action == "random" else client.repeat)(int(item.value))
        elif action in {"save_playlist", "load_playlist", "delete_playlist"} and item.name:
            {"save_playlist": client.save, "load_playlist": client.load, "delete_playlist": client.rm}[action](item.name)
        else:
            raise HTTPException(422, "Missing or invalid command parameters")
    return {"ok": True}

class Calibration(BaseModel):
    filters: list[Filter] = Field(default_factory=list, max_length=192)
    rate: int = Field(48000, ge=44100, le=768000)
    left_gain: float = Field(0, ge=-24, le=24)
    right_gain: float = Field(0, ge=-24, le=24)
    left_delay: float = Field(0, ge=0, le=100)
    right_delay: float = Field(0, ge=0, le=100)
    left_invert: bool = False
    right_invert: bool = False
    headroom: float | None = Field(None, ge=-60, le=0)

class ImportTable(BaseModel):
    text: str = Field(max_length=100000)
    channel: Literal["Left", "Right", "Stereo"] = "Stereo"

@app.post("/api/calibration/response")
def response(profile: Calibration):
    return analysis(profile.filters, profile.rate, [profile.left_gain, profile.right_gain])

@app.post("/api/calibration/windows-dsp", response_class=PlainTextResponse)
def windows_dsp_profile(profile: Calibration):
    headroom = profile.headroom
    if headroom is None:
        headroom = analysis(profile.filters, profile.rate, [profile.left_gain, profile.right_gain])["recommendedHeadroom"]
    lines = [
        "# OpenRoom stereo calibration",
        f"If: sampleRate == {profile.rate}",
    ]
    for channel, side in (("L", "Left"), ("R", "Right")):
        gain = getattr(profile, f"{side.lower()}_gain")
        delay = getattr(profile, f"{side.lower()}_delay")
        lines.extend((f"Channel: {channel}", f"Preamp: {headroom + gain:.12g} dB"))
        if getattr(profile, f"{side.lower()}_invert"):
            lines.append(f"Copy: {channel}=-1*{channel}")
        if delay:
            lines.append(f"Delay: {delay:.12g} ms")
        for row in profile.filters:
            if row.enabled and row.channel in (side, "Stereo"):
                numerator, denominator = coefficients(row, profile.rate)
                values = " ".join(f"{value:.17g}" for value in (*numerator, *denominator))
                lines.append(f"Filter: ON IIR Order 2 Coefficients {values}")
    lines.extend(("EndIf:", "Channel: all", ""))
    return "\n".join(lines)


@app.post("/api/calibration/preview")
def preview(table: ImportTable):
    return parse_filters(table.text, table.channel)

@app.post("/api/calibration/fir")
async def inspect_fir(request: Request):
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > 32_000_000:
            raise HTTPException(413, "WAV file exceeds 32 MB")
    try:
        with wave.open(BytesIO(data), "rb") as impulse:
            channels = impulse.getnchannels()
            frames = impulse.getnframes()
            rate = impulse.getframerate()
            width = impulse.getsampwidth()
            if channels not in (1, 2) or not frames or rate <= 0:
                raise HTTPException(422, "Expected a nonempty mono or stereo PCM WAV")
            if len(impulse.readframes(frames)) != frames * channels * width:
                raise HTTPException(422, "WAV data is truncated")
    except (wave.Error, EOFError, ValueError) as error:
        raise HTTPException(422, "Expected a valid integer PCM WAV") from error
    return {"channels": channels, "frames": frames, "rate": rate, "bits": width * 8,
            "duration_ms": round(frames / rate * 1000, 2)}

def dsp_profiles():
    path = config_path("dsp")
    settings = read_config(path)
    if settings is None:
        with database() as db:
            settings = {name: json.loads(body) for name, body in db.execute("SELECT name, body FROM profiles")}
        if settings:
            write_config(path, settings)
    return settings


@app.get("/api/profiles")
def profiles():
    with configuration_lock:
        settings = dsp_profiles()
        return [{"name": name, **settings[name]} for name in sorted(settings)]


@app.put("/api/profiles/{name}")
def save_profile(name: str, profile: Calibration):
    if not name.strip() or len(name) > 100:
        raise HTTPException(422, "Profile name must contain 1–100 characters")
    analysis(profile.filters, profile.rate, [profile.left_gain, profile.right_gain])
    with configuration_lock:
        settings = dsp_profiles()
        settings[name] = profile.model_dump(mode="json")
        write_config(config_path("dsp"), settings)
    return {"ok": True}


@app.delete("/api/profiles/{name}")
def delete_profile(name: str):
    with configuration_lock:
        settings = dsp_profiles()
        if name not in settings:
            raise HTTPException(404, "Profile unavailable")
        del settings[name]
        write_config(config_path("dsp"), settings)
    return {"ok": True}

remote = project / "remote" / "dist"
if remote.is_dir():
    app.mount("/assets", StaticFiles(directory=remote / "assets"), name="assets")
    @app.get("/")
    def home():
        return FileResponse(remote / "index.html")

    @app.get("/openroom.webmanifest")
    def manifest():
        return FileResponse(remote / "openroom.webmanifest", media_type="application/manifest+json")

    @app.get("/icon-{size}.png")
    def icon(size: Literal["192", "512"]):
        return FileResponse(remote / f"icon-{size}.png", media_type="image/png")
