"""Read-only TIDAL catalog access using the official client-credentials flow."""
import base64
import json
import os
import re
from threading import Lock
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import APIRouter, HTTPException, Query, Response

from .configuration import config_path, read_config, user_config_folder, write_config

router = APIRouter(prefix="/api/tidal", tags=["TIDAL"])


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


opener = build_opener(NoRedirect())
token_lock = Lock()
cached_token = None
token_expiry = 0.0


def load_local_credentials():
    path = config_path("tidal")
    settings = read_config(path)
    keys = {
        "client_id": "TIDAL_CLIENT_ID",
        "client_secret": "TIDAL_CLIENT_SECRET",
        "country_code": "TIDAL_COUNTRY_CODE",
    }
    if settings is None:
        try:
            lines = (user_config_folder() / "tidal.env").read_text(encoding="utf-8-sig").splitlines()
        except FileNotFoundError:
            return
        legacy = dict(line.split("=", 1) for line in lines if "=" in line)
        settings = {key: legacy[name].strip() for key, name in keys.items() if name in legacy}
        if settings:
            write_config(path, settings)
    for key, name in keys.items():
        value = settings.get(key)
        if isinstance(value, str) and value.strip():
            os.environ.setdefault(name, value.strip())


def credentials():
    return (os.environ.get("TIDAL_CLIENT_ID", "").strip(),
            os.environ.get("TIDAL_CLIENT_SECRET", "").strip())


def read_json(request):
    with opener.open(request, timeout=8) as response:
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("TIDAL response too large")
    return json.loads(raw)


def token(force=False):
    global cached_token, token_expiry
    with token_lock:
        if not force and cached_token and monotonic() < token_expiry:
            return cached_token
        client, secret = credentials()
        basic = base64.b64encode(f"{client}:{secret}".encode()).decode()
        response = read_json(Request(
            "https://auth.tidal.com/v1/oauth2/token", data=b"grant_type=client_credentials",
            headers={"Authorization": "Basic " + basic,
                     "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        ))
        value = response.get("access_token")
        if not isinstance(value, str) or not value:
            raise ValueError("Missing access token")
        cached_token = value
        token_expiry = monotonic() + max(0, min(86400, int(response["expires_in"])) - 30)
        return cached_token


@router.get("/status")
def status():
    country = os.environ.get("TIDAL_COUNTRY_CODE", "").upper()
    return {"configured": all(credentials()) and bool(re.fullmatch(r"[A-Z]{2}", country)), "playback": False}


def catalog(document):
    data = document.get("data") or []
    relationships = data[0].get("relationships", {}) if data else {}
    resources = {(item["type"], item["id"]): item for item in document.get("included", [])}
    for kind in ("tracks", "albums", "artists"):
        for row in relationships.get(kind, {}).get("data", [])[:15]:
            entry = resources.get((kind, row["id"]), {})
            attrs = entry.get("attributes", {})
            title = attrs.get("title") or attrs.get("name")
            if not title:
                continue
            artist_refs = entry.get("relationships", {}).get("artists", {}).get("data", [])
            names = [resources.get(("artists", ref["id"]), {}).get("attributes", {}).get("name") for ref in artist_refs]
            yield {"id": row["id"], "type": kind, "title": title, "artists": [name for name in names if name]}


@router.get("/search")
def search(response: Response, q: str = Query(min_length=2, max_length=150)):
    if not status()["configured"]:
        raise HTTPException(503, "Set TIDAL developer credentials and a country code on the Core first.")
    query = q.strip()
    if len(query) < 2:
        raise HTTPException(422, "Enter at least two characters.")
    country = os.environ["TIDAL_COUNTRY_CODE"].upper()
    url = "https://openapi.tidal.com/v2/searchResults?" + urlencode({
        "filter[query]": query, "countryCode": country, "include": "tracks.artists,albums.artists,artists",
    })

    def search_catalog(bearer):
        return read_json(Request(url, headers={"Authorization": "Bearer " + bearer,
                                             "Accept": "application/vnd.api+json"}))

    try:
        access_token = token()
        try:
            document = search_catalog(access_token)
        except HTTPError as error:
            if error.code != 401:
                raise
            document = search_catalog(token(force=True))
        results = list(catalog(document))
    except HTTPError as error:
        if error.code == 429:
            raise HTTPException(429, "TIDAL's request limit has been reached. Try again later.") from None
        if error.code in (401, 403):
            raise HTTPException(502, "TIDAL rejected access. Check the developer credentials and app permissions.") from None
        raise HTTPException(502, "TIDAL catalog search is temporarily unavailable.") from None
    except (URLError, TimeoutError, ValueError, TypeError, AttributeError, KeyError):
        raise HTTPException(502, "TIDAL catalog search is temporarily unavailable.") from None
    response.headers["Cache-Control"] = "no-store"
    return {"results": results}
