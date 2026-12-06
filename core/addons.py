"""Runtime configuration for bundled add-ons and the managed MPD buffer."""
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

BUFFER_SIZES = {2, 4, 8, 16, 32}
DEFAULT_BUFFER = 4

def buffer_size(file):
    try:
        size = int(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return DEFAULT_BUFFER
    return size if size in BUFFER_SIZES else DEFAULT_BUFFER

def write_buffer(file, size):
    file.parent.mkdir(parents=True, exist_ok=True)
    staged = None
    try:
        with tempfile.NamedTemporaryFile(dir=file.parent, mode="w", encoding="utf-8", delete=False) as output:
            staged = Path(output.name)
            output.write(str(size) + "\n")
        staged.replace(file)
    finally:
        if staged:
            staged.unlink(missing_ok=True)

def radio_stations():
    """Only the Core operator configures stream URLs."""
    try:
        stations = json.loads(os.environ.get("OPENROOM_RADIO_STATIONS", "[]") or "[]")
    except ValueError:
        return []
    valid = []
    if not isinstance(stations, list):
        return valid
    for station in stations[:100]:
        if not isinstance(station, dict):
            continue
        name, url = station.get("name"), station.get("url")
        if not isinstance(name, str) or not name.strip() or not isinstance(url, str) or len(url) > 2000:
            continue
        if any(ord(char) < 33 or ord(char) == 127 for char in url):
            continue
        try:
            parsed = urlsplit(url)
            if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password:
                valid.append({"name": name.strip()[:100], "url": url})
        except ValueError:
            continue
    return valid
