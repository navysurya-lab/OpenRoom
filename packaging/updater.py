"""Apply a bundled OpenRoom Windows update to a user-selected installation."""
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
from uuid import uuid4
from zipfile import ZipFile

PAYLOAD_SHA256 = ""
REQUIRED = {"Launch.exe", "Kill.exe", "VERSION", "windows-desktop.pyc", "WebView2Loader.dll",
            "runtime/python.exe", "mpd/mpd.exe", "remote/dist/index.html"}


def version(text):
    items = text.strip().split(".")
    if len(items) != 3 or any(not item.isascii() or not item.isdecimal() for item in items):
        raise ValueError("Invalid OpenRoom version.")
    return tuple(map(int, items))


def ensure_install(root):
    if root.is_symlink() or root.is_junction() or not (root / "Launch.exe").is_file() or not (root / "VERSION").is_file():
        raise ValueError("Choose the OpenRoom folder that contains Launch.exe and VERSION.")


def stage_update(package, root, staging):
    with package.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != PAYLOAD_SHA256:
            raise ValueError("The bundled update did not pass its checksum.")
    with ZipFile(package) as zipfile:
        validated = {}
        prefixes = set()
        for entry in zipfile.infolist():
            raw = entry.filename
            parts = raw.rstrip("/").split("/")
            if len(parts) < 1 or "\\" in raw or any(
                p in {"", ".", ".."} or ":" in p or p.endswith((" ", ".")) for p in parts
            ) or stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError("The update archive contains an invalid path.")
            prefixes.add(parts[0])
            if len(parts) == 1:
                if not entry.is_dir():
                    raise ValueError("The update archive has an invalid root.")
                continue
            relative = PurePosixPath(*parts[1:])
            key = str(relative).casefold()
            if key in validated:
                raise ValueError("The update archive has duplicate paths.")
            validated[key] = (relative, entry)
        if len(prefixes) != 1 or not {name.casefold() for name in REQUIRED} <= validated.keys():
            raise ValueError("The update archive is incomplete.")
        incoming = version(zipfile.read(validated["version"][1]).decode())
        if incoming <= version((root / "VERSION").read_text(encoding="utf-8")):
            raise ValueError("The selected installation is already at this version or newer.")
        for relative, entry in validated.values():
            target = staging.joinpath(*relative.parts)
            if entry.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zipfile.open(entry) as source, target.open("xb") as destination:
                    shutil.copyfileobj(source, destination)
    managed = {path.name.casefold() for path in staging.iterdir()}
    for path in root.iterdir():
        if path.name.casefold() in managed:
            continue
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"Move the linked item {path.name} out of the install folder before updating.")
        if path.is_dir():
            shutil.copytree(path, staging / path.name, symlinks=True)
        else:
            shutil.copy2(path, staging / path.name)


def apply_update(root, package, ready):
    ensure_install(root)
    backup = root.with_name(root.name + ".backup-" + uuid4().hex[:10])
    with tempfile.TemporaryDirectory(prefix=".openroom-update-", dir=root.parent) as temporary:
        staging = Path(temporary) / "new"
        staging.mkdir()
        stage_update(package, root, staging)
        ready()
        root.rename(backup)
        try:
            staging.rename(root)
        except OSError as error:
            try:
                backup.rename(root)
            except OSError:
                raise RuntimeError(f"Restore the previous installation by renaming {backup} back to {root}.") from error
            raise
    return backup


class BrowseInfo(ctypes.Structure):
    _fields_ = [("owner", wintypes.HWND), ("root", ctypes.c_void_p), ("name", wintypes.LPWSTR),
                ("title", wintypes.LPCWSTR), ("flags", wintypes.UINT), ("callback", ctypes.c_void_p),
                ("parameter", wintypes.LPARAM), ("image", ctypes.c_int)]


def pick_installation():
    shell = ctypes.WinDLL("shell32")
    ole = ctypes.WinDLL("ole32")
    ole.CoInitializeEx.argtypes = (ctypes.c_void_p, wintypes.DWORD)
    ole.CoInitializeEx.restype = ctypes.c_long
    ole.CoTaskMemFree.argtypes = (ctypes.c_void_p,)
    shell.SHBrowseForFolderW.argtypes = (ctypes.POINTER(BrowseInfo),)
    shell.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell.SHGetPathFromIDListW.argtypes = (ctypes.c_void_p, wintypes.LPWSTR)
    shell.SHGetPathFromIDListW.restype = wintypes.BOOL
    if ole.CoInitializeEx(None, 2) < 0:
        raise RuntimeError("Windows could not open the folder picker.")
    try:
        info = BrowseInfo(title="Select the original OpenRoom folder containing Launch.exe", flags=0x41)
        selected = shell.SHBrowseForFolderW(ctypes.byref(info))
        if not selected:
            return None
        try:
            path = ctypes.create_unicode_buffer(260)
            if not shell.SHGetPathFromIDListW(selected, path):
                raise ValueError("The selected folder is not accessible.")
            return Path(path.value)
        finally:
            ole.CoTaskMemFree(selected)
    finally:
        ole.CoUninitialize()


def require_closed():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenJobObjectW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.OpenJobObjectW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.OpenJobObjectW(4, False, r"Local\OpenRoom.Desktop.Job.v1")
    if handle:
        kernel.CloseHandle(handle)
    if handle or ctypes.get_last_error() not in (0, 2):
        raise RuntimeError("Close OpenRoom before updating. If it hangs, use Kill.exe in the original folder.")


def main():
    user32 = ctypes.WinDLL("user32")
    user32.MessageBoxW.argtypes = (wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT)
    try:
        root = pick_installation()
        if root is None:
            return
        ensure_install(root)
        if user32.MessageBoxW(None, f"Update this installation?\n\n{root}", "OpenRoom Update", 0x124) != 6:
            return
        require_closed()
        package = Path(__file__).resolve().parent / "OpenRoom-update.zip"
        if package.is_relative_to(root):
            raise ValueError("Extract the updater to a separate folder outside the OpenRoom installation.")
        backup = apply_update(root, package, require_closed)
        user32.MessageBoxW(None, f"Update installed. Start Launch.exe in the original folder.\n\nBackup: {backup}",
                           "OpenRoom Update", 0x40)
    except (OSError, ValueError, RuntimeError) as error:
        user32.MessageBoxW(None, str(error), "OpenRoom update could not finish", 0x10)


if __name__ == "__main__":
    main()
