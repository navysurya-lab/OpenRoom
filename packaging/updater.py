"""Install or update a Windows OpenRoom release from a verified payload."""
import ctypes
import time
from ctypes import wintypes
import hashlib
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
from uuid import uuid4
import sys
from zipfile import BadZipFile, ZipFile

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


def extract_release(package, staging, current_version=None):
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
        if current_version is not None and incoming <= version(current_version):
            raise ValueError("The selected installation is already at this version or newer.")
        for relative, entry in validated.values():
            target = staging.joinpath(*relative.parts)
            if entry.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zipfile.open(entry) as source, target.open("xb") as destination:
                    shutil.copyfileobj(source, destination)


def stage_update(package, root, staging):
    extract_release(package, staging, (root / "VERSION").read_text(encoding="utf-8"))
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


def publish(staging, root, backup, register):
    if backup is not None:
        root.rename(backup)
    published = False
    try:
        staging.rename(root)
        published = True
        register(root)
    except OSError as error:
        try:
            if published:
                root.rename(staging)
            if backup is not None:
                backup.rename(root)
        except OSError as rollback_error:
            raise RuntimeError(f"Automatic rollback failed. Check {root} and its backup at {backup}.") from rollback_error
        raise error


def apply_update(root, package, ready, register=lambda root: None):
    ensure_install(root)
    backup = root.with_name(root.name + ".backup-" + uuid4().hex[:10])
    with tempfile.TemporaryDirectory(prefix=".openroom-update-", dir=root.parent) as temporary:
        staging = Path(temporary) / "new"
        staging.mkdir()
        stage_update(package, root, staging)
        ready()
        publish(staging, root, backup, register)
    return backup


def install_release(root, package, register):
    if root == root.parent or root.is_symlink() or root.is_junction():
        raise ValueError("Choose a dedicated OpenRoom folder.")
    if root.exists():
        if not root.is_dir() or any(root.iterdir()):
            raise ValueError("Choose a new or empty folder. To upgrade an existing copy, use OpenRoom Update.")
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".openroom-install-", dir=root.parent) as temporary:
        staging = Path(temporary) / "new"
        staging.mkdir()
        extract_release(package, staging)
        backup = None
        if root.exists():
            if not root.is_dir() or root.is_symlink() or root.is_junction() or any(root.iterdir()):
                raise ValueError("The selected folder is no longer empty.")
            backup = Path(temporary) / "previous-empty-folder"
        publish(staging, root, backup, register)


REGISTRY = r"Software\OpenRoom\Installations"


def registry_entry(root, create=False):
    import winreg

    target = str(root.resolve())
    identifier = hashlib.sha256(os.path.normcase(target).encode("utf-8")).hexdigest()
    entry = REGISTRY + "\\" + identifier
    view = winreg.KEY_WOW64_64KEY
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, entry, 0, winreg.KEY_SET_VALUE | view)
    except FileNotFoundError:
        if not create:
            return
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, entry, 0, winreg.KEY_SET_VALUE | view) as key:
                winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, release_version(root))
                winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, target)
        except OSError:
            try:
                winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, entry, view)
            except OSError:
                pass
            raise
    else:
        with key:
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, release_version(root))


def release_version(root):
    return (root / "VERSION").read_text(encoding="utf-8").strip()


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
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    mutex = kernel.CreateMutexW(None, False, r"Local\OpenRoom.Setup.v1")
    lock_error = ctypes.get_last_error()
    operation, destination, executable = sys.argv[1:]
    title = "OpenRoom Setup" if operation == "install" else "OpenRoom Update"
    try:
        if not mutex or lock_error == 183:
            raise RuntimeError("Finish the other OpenRoom setup or update first.")
        root = Path(destination).absolute()
        if root.is_symlink() or root.is_junction():
            raise ValueError("Choose the actual OpenRoom folder.")
        root = root.resolve()
        package = Path(__file__).resolve().parent / "OpenRoom-payload.zip"
        if operation == "install":
            install_release(root, package, lambda path: registry_entry(path, create=True))
        else:
            ensure_install(root)
            if Path(executable).resolve().is_relative_to(root):
                raise ValueError("Move the updater outside the OpenRoom folder before running it.")
            if operation == "update-on-exit":
                deadline = time.monotonic() + 60
                while True:
                    try:
                        require_closed()
                        break
                    except RuntimeError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.25)
            else:
                require_closed()
            backup = apply_update(root, package, require_closed, registry_entry)
            message = f"Update installed. Start Launch.exe in the original folder.\n\nBackup: {backup}"
            user32.MessageBoxW(None, message, title, 0x40)
        return 0
    except (OSError, ValueError, RuntimeError, BadZipFile) as error:
        user32.MessageBoxW(None, str(error), title, 0x10)
        return 1
    finally:
        if mutex:
            kernel.CloseHandle(mutex)


if __name__ == "__main__":
    raise SystemExit(main())
