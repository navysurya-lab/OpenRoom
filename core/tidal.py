"""Read-only TIDAL catalog and account access through the official API."""
import base64
import hashlib
import json
import os
import re
import secrets
import webbrowser
from threading import Lock
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import APIRouter, HTTPException, Query, Request as LocalRequest, Response
from fastapi.responses import PlainTextResponse, RedirectResponse

from .configuration import config_path, read_config, user_config_folder, write_config

router = APIRouter(prefix="/api/tidal", tags=["TIDAL"])


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


opener = build_opener(NoRedirect())
token_lock = Lock()
cached_token = None
token_expiry = 0.0

PUBLIC_CLIENT_ID = "DuI8snWYOqXcgfnQ"
ACCOUNT_CALLBACK = "http://127.0.0.1:8765/api/tidal/account/callback"
TOKEN_URL = "https://auth.tidal.com/v1/oauth2/token"
SCOPE = "collection.read"
account_lock = Lock()
authorization = None
account_error = None
account_access_token = None
account_expiry = 0.0
response_headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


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


def local_account_request(request, *, require_origin=False):
    if (not request.client or request.client.host not in {"127.0.0.1", "::1"}
            or request.url.hostname not in {"127.0.0.1", "localhost"}):
        raise HTTPException(403, "Manage your TIDAL account from OpenRoom on this computer.")
    if require_origin and request.headers.get("origin") != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(403, "Open the TIDAL page in OpenRoom first.")


def exchange_account_token(**fields):
    global account_access_token, account_expiry
    document = read_json(Request(
        TOKEN_URL, data=urlencode({"client_id": PUBLIC_CLIENT_ID, **fields}).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
    ))
    access = document["access_token"]
    refresh = document.get("refresh_token") or fields.get("refresh_token")
    if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
        raise ValueError("Incomplete TIDAL token response")
    expires = int(document["expires_in"])
    write_config(config_path("tidal-account"), {"refresh_token": refresh})
    account_access_token = access
    account_expiry = monotonic() + max(0, min(86400, expires) - 30)
    return access


def user_token(force=False):
    global account_access_token
    with account_lock:
        if not force and account_access_token and monotonic() < account_expiry:
            return account_access_token
        refresh = (read_config(config_path("tidal-account")) or {}).get("refresh_token")
        if not refresh:
            return None
        try:
            return exchange_account_token(grant_type="refresh_token", refresh_token=refresh)
        except HTTPError as error:
            if error.code in {400, 401}:
                config_path("tidal-account").unlink(missing_ok=True)
                account_access_token = None
                raise HTTPException(401, "Your TIDAL sign-in expired. Connect your account again.") from None
            raise


@router.get("/account")
def tidal_account(request: LocalRequest, response: Response):
    local_account_request(request)
    response.headers.update(response_headers)
    with account_lock:
        return {"connected": config_path("tidal-account").is_file(),
                "available": request.url.port == 8765,
                "pending": bool(authorization and authorization[2] > monotonic()),
                "error": account_error}


@router.post("/account/connect")
def connect_account(request: LocalRequest, response: Response):
    global authorization, account_error
    local_account_request(request, require_origin=True)
    if request.url.port != 8765:
        raise HTTPException(409, "OpenRoom must use its default port 8765 for TIDAL sign-in.")
    with account_lock:
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        encoded = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        authorization = (state, verifier, monotonic() + 300)
        account_error = None
    sign_in = "https://login.tidal.com/authorize?" + urlencode({
        "response_type": "code", "client_id": PUBLIC_CLIENT_ID, "redirect_uri": ACCOUNT_CALLBACK,
        "scope": SCOPE, "code_challenge_method": "S256", "code_challenge": encoded, "state": state,
    })
    response.headers.update(response_headers)
    try:
        opened = webbrowser.open(sign_in)
    except (OSError, webbrowser.Error):
        opened = False
    return {"url": None if opened else sign_in}


@router.get("/account/callback", include_in_schema=False)
def account_callback(request: LocalRequest, state: str = "", code: str = ""):
    global authorization, account_error
    local_account_request(request)
    with account_lock:
        pending = authorization
        if not pending or pending[2] <= monotonic() or not secrets.compare_digest(pending[0], state):
            return PlainTextResponse("This TIDAL sign-in request expired. Return to OpenRoom and try again.",
                                     status_code=400, headers=response_headers)
        authorization = None
        if not code:
            account_error = "TIDAL access was not granted."
        else:
            try:
                exchange_account_token(grant_type="authorization_code", code=code,
                                       redirect_uri=ACCOUNT_CALLBACK, code_verifier=pending[1])
            except (OSError, ValueError, TypeError, KeyError):
                account_error = "TIDAL could not connect this account. Try again."
    return RedirectResponse("/api/tidal/account/complete", status_code=303, headers=response_headers)


@router.get("/account/complete", include_in_schema=False)
def account_complete(request: LocalRequest):
    local_account_request(request)
    return PlainTextResponse(account_error or "TIDAL is connected. Return to OpenRoom.",
                             headers=response_headers)


@router.delete("/account")
def disconnect_account(request: LocalRequest):
    global authorization, account_error, account_access_token
    local_account_request(request, require_origin=True)
    with account_lock:
        config_path("tidal-account").unlink(missing_ok=True)
        authorization = account_error = account_access_token = None
    return Response(status_code=204, headers=response_headers)


def catalog_token(force=False):
    return user_token(force) or token(force)


@router.get("/collection")
def collection(request: LocalRequest, response: Response, kind: str = "tracks"):
    local_account_request(request)
    resources = {"tracks": "userCollectionTracks", "albums": "userCollectionAlbums",
                 "artists": "userCollectionArtists"}
    if kind not in resources:
        raise HTTPException(422, "Choose tracks, albums, or artists.")
    params = urlencode({"countryCode": country_code(), "include": "items"})
    try:
        access = user_token()
        if not access:
            raise HTTPException(401, "Connect your TIDAL account first.")
        document = read_json(Request(
            f"https://openapi.tidal.com/v2/{resources[kind]}/me/relationships/items?{params}",
            headers={"Authorization": "Bearer " + access, "Accept": "application/vnd.api+json"},
        ))
        entries = {(item["type"], item["id"]): item for item in document.get("included", [])}
        items = []
        for reference in document.get("data", []):
            item = entries.get((reference["type"], reference["id"]), {})
            details = item.get("attributes", {})
            title = details.get("title") or details.get("name")
            if title:
                items.append({"id": reference["id"], "type": kind, "title": title, "artists": []})
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "TIDAL could not load your collection.") from None
    response.headers.update(response_headers)
    return {"results": items}


def country_code():
    return os.environ.get("TIDAL_COUNTRY_CODE", "HK").upper()


@router.get("/status")
def status():
    country = country_code()
    return {"configured": (all(credentials()) or config_path("tidal-account").is_file()) and bool(re.fullmatch(r"[A-Z]{2}", country)), "playback": False}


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
        raise HTTPException(503, "Connect your TIDAL account first.")
    query = q.strip()
    if len(query) < 2:
        raise HTTPException(422, "Enter at least two characters.")
    country = country_code()
    url = "https://openapi.tidal.com/v2/searchResults?" + urlencode({
        "filter[query]": query, "countryCode": country, "include": "tracks.artists,albums.artists,artists",
    })

    def search_catalog(bearer):
        return read_json(Request(url, headers={"Authorization": "Bearer " + bearer,
                                             "Accept": "application/vnd.api+json"}))

    try:
        access_token = catalog_token()
        try:
            document = search_catalog(access_token)
        except HTTPError as error:
            if error.code != 401:
                raise
            document = search_catalog(catalog_token(force=True))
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
