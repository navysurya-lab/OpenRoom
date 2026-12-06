"""Check the configured GitHub release channel on packaged app startup."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile
from threading import Lock, Thread
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import APIRouter, HTTPException, Request as LocalRequest

from .configuration import config_path, read_config

router = APIRouter(prefix="/api/updates")
lock = Lock()
state = {"status": "disabled"}
ready_package = None
API = "https://api.github.com"
DEFAULT_REPOSITORY = "navysurya-lab/OpenRoom"
MAX_PACKAGE = 100_000_000


class GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        target = urlsplit(new_url)
        if target.scheme != "https" or target.hostname not in {
            "release-assets.githubusercontent.com", "objects.githubusercontent.com",
        }:
            return None
        # GitHub redirects asset downloads to a signed URL on a different host.
        return Request(new_url, headers={"User-Agent": "OpenRoom"})


opener = build_opener(GitHubRedirect())


@dataclass(frozen=True)
class Asset:
    id: int
    name: str
    digest: str
    size: int


def version_tuple(version):
    if not isinstance(version, str) or not re.fullmatch(r"v?\d{1,9}\.\d{1,9}\.\d{1,9}", version):
        raise ValueError("Invalid release version")
    return tuple(map(int, version.removeprefix("v").split(".")))


def download_asset(release, current_version, system):
    version = release.get("tag_name")
    if release.get("draft") or release.get("prerelease") or version_tuple(version) <= version_tuple(current_version):
        return None
    version = version.removeprefix("v")
    names = {"Windows": f"OpenRoom-{version}-Setup-and-Update.exe", "Linux": f"openroom_{version}_amd64.deb"}
    for entry in release.get("assets", []):
        if entry.get("name") != names.get(system):
            continue
        digest, size, asset_id = entry.get("digest"), entry.get("size"), entry.get("id")
        if (not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest)
                or type(size) is not int or not 0 < size <= MAX_PACKAGE
                or type(asset_id) is not int or asset_id <= 0):
            raise ValueError("GitHub asset metadata is incomplete")
        return Asset(asset_id, entry["name"], digest[7:], size)
    raise ValueError("Update package is missing")


def github_request(path, token, accept):
    headers = {"User-Agent": "OpenRoom", "Accept": accept}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return opener.open(Request(API + path, headers=headers), timeout=15)


def matches_asset(path, asset):
    with path.open("rb") as stream:
        return path.stat().st_size == asset.size and hashlib.file_digest(stream, "sha256").hexdigest() == asset.digest


def fetch_package(path, asset, endpoint, token):
    if path.is_file() and matches_asset(path, asset):
        return
    staged = None
    try:
        with github_request(endpoint, token, "application/octet-stream") as source, NamedTemporaryFile(
            dir=path.parent, delete=False
        ) as file:
            staged = Path(file.name)
            remaining = asset.size
            while block := source.read(128 * 1024):
                remaining -= len(block)
                if remaining < 0:
                    raise ValueError("Update exceeded its expected size")
                file.write(block)
        if not matches_asset(staged, asset):
            raise ValueError("Update checksum did not match GitHub")
        staged.replace(path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def set_status(status, **details):
    with lock:
        state.clear()
        state.update(status=status, **details)


def check(current_version, update_dir):
    global ready_package
    try:
        settings = read_config(config_path("updates")) or {}
        repo = os.getenv("OPENROOM_GITHUB_REPO") or settings.get("repository", DEFAULT_REPOSITORY)
        system = platform.system()
        if not repo or system not in {"Linux", "Windows"} or platform.machine().lower() not in {"x86_64", "amd64"}:
            set_status("disabled")
            return
        if not isinstance(repo, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", repo):
            raise ValueError("Invalid GitHub repository")
        token = os.getenv("OPENROOM_GITHUB_TOKEN") or settings.get("token")
        endpoint = f"/repos/{repo}/releases"
        with github_request(endpoint + "/latest", token, "application/vnd.github+json") as response:
            document = response.read(2_000_001)
            if len(document) > 2_000_000:
                raise ValueError("GitHub response was too large")
        release = json.loads(document)
        asset = download_asset(release, current_version, system)
        if asset is None:
            set_status("current")
            return
        version = release["tag_name"].removeprefix("v")
        set_status("downloading", version=version)
        update_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = update_dir / asset.name
        fetch_package(path, asset, f"{endpoint}/assets/{asset.id}", token)
        ready_package = (path, asset)
        set_status("ready", version=version)
    except (HTTPError, URLError, OSError, ValueError, TypeError, AttributeError):
        set_status("error")


def start_update_check(version, data):
    set_status("checking")
    Thread(target=check, args=(version, data / "updates"), daemon=True).start()


@router.get("")
def status():
    with lock:
        return dict(state)


@router.post("/install")
def open_installer(request: LocalRequest):
    if request.url.hostname not in {"127.0.0.1", "localhost", "::1"} or (
        not request.client or request.client.host not in {"127.0.0.1", "::1"}
    ):
        raise HTTPException(403, "OpenRoom updates can only be installed on this computer")
    with lock:
        package = ready_package
    if package is None:
        raise HTTPException(409, "No verified update is ready")
    path, asset = package
    try:
        if not matches_asset(path, asset):
            raise HTTPException(409, "The downloaded update changed. Restart OpenRoom to download it again.")
        if sys.platform == "win32":
            install_root = Path(sys.executable).resolve().parents[1]
            if not (install_root / "Launch.exe").is_file():
                raise OSError("Missing packaged launcher")
            environment = {**os.environ, "OPENROOM_UPDATE_TARGET": str(install_root)}
            # The installer does not need the Core environment or API keys.
            environment = {key: value for key, value in environment.items()
                           if not key.startswith("TIDAL_") and key not in {"GROQ_API_KEY", "OPENROOM_GITHUB_TOKEN"}}
            subprocess.Popen([str(path)], env=environment,
                             creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_BREAKAWAY_FROM_JOB)
            instructions = "Close OpenRoom within 60 seconds to start installing the update."
        else:
            terminal = shutil.which("x-terminal-emulator")
            if not terminal or not shutil.which("sudo") or not shutil.which("apt"):
                raise OSError("Missing desktop terminal or package manager")
            subprocess.Popen([terminal, "-e", "sudo", "apt", "install", str(path)], start_new_session=True)
            instructions = "Approve installation in the Debian package manager terminal."
    except OSError:
        raise HTTPException(503, "Could not open the installer for this update") from None
    return {"instructions": instructions}
