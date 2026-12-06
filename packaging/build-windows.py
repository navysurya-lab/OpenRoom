"""Cross-package OpenRoom for Windows x64 with CPython 3.13 and a PE launcher."""
import argparse
import compileall
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import urllib.request
import tarfile
import io
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PYTHON_VERSION = "3.13.14"
RUNTIME_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embeddable-amd64.zip"

ASSETS = {
    "mpd.exe": ("https://musicpd.org/download/win32/0.25.1/mpd.exe", "029c371aeaaf743d0870503456b44972f1b30f96cb2642c1982cdd27ae9a2d60"),
    "mpd-0.25.1.tar.xz": ("https://www.musicpd.org/download/mpd/0.25/mpd-0.25.1.tar.xz", "ff0fb99856ba4815aa0d311709b546fb2f6a2a81b10a06a1504f42679d90ddc1"),
    "webview2.nupkg": ("https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.4370.26/microsoft.web.webview2.1.0.4370.26.nupkg", "1c0dacac84b70109b3fd42f90c53a0ba942abc3a87590d7a4e0ccd86e4a06cf4"),
}

def download(url, expected):
    with urllib.request.urlopen(url, timeout=50) as response:
        contents = response.read()
    if hashlib.sha256(contents).hexdigest() != expected.lower():
        raise ValueError(f"SHA-256 mismatch for {url}")
    return contents

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--runtime-sha256", default="2dcbfaca0c0742b6201209e5dbfc129ef5602e44544d6313b09eabc3931cdf65")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 13):
        parser.error("Build with Python 3.13 to match Windows bytecode")
    args.output.mkdir(parents=True, exist_ok=True)
    version = (ROOT / "VERSION").read_text().strip()
    name = f"OpenRoom-{version}-windows-x64"
    with TemporaryDirectory(prefix="openroom-win-") as temporary:
        stage = Path(temporary) / name
        runtime = stage / "runtime"
        runtime.mkdir(parents=True)
        with ZipFile(io.BytesIO(download(RUNTIME_URL, args.runtime_sha256))) as archive:
            archive.extractall(runtime)
        mpd = stage / "mpd"
        mpd.mkdir()
        for filename in ("mpd.exe", "mpd-0.25.1.tar.xz"):
            (mpd / filename).write_bytes(download(*ASSETS[filename]))
        with tarfile.open(mpd / "mpd-0.25.1.tar.xz") as source:
            for member in source.getmembers():
                if member.name.endswith("/COPYING") and member.isfile():
                    (mpd / "COPYING").write_bytes(source.extractfile(member).read())
                    break
        include = Path(temporary) / "include"
        include.mkdir()
        (include / "EventToken.h").write_text("#pragma once\ntypedef struct EventRegistrationToken { long long value; } EventRegistrationToken;\n")
        with ZipFile(io.BytesIO(download(*ASSETS["webview2.nupkg"]))) as sdk:
            (include / "WebView2.h").write_bytes(sdk.read("build/native/include/WebView2.h"))
            (stage / "WebView2Loader.dll").write_bytes(sdk.read("build/native/x64/WebView2Loader.dll"))
            for filename in ("LICENSE.txt", "NOTICE.txt"):
                (stage / ("WebView2-" + filename)).write_bytes(sdk.read(filename))
        (runtime / "python313._pth").write_text("python313.zip\n.\n..\n../vendor\n")
        subprocess.run([
            sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
            "--target", str(stage / "vendor"), "--platform", "win_amd64", "--python-version", "3.13",
            "--only-binary=:all:", "--no-compile", "-r", str(ROOT / "packaging/requirements-release.txt"),
            "colorama==0.4.6",
        ], check=True)
        shutil.copytree(ROOT / "core", stage / "core", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(ROOT / "packaging/launch.py", stage / "launch.py")
        shutil.copyfile(ROOT / "packaging/windows-desktop.py", stage / "windows-desktop.py")
        for source in (stage / "core", stage / "launch.py", stage / "windows-desktop.py"):
            if source.is_dir():
                result = compileall.compile_dir(source, quiet=1, legacy=True, stripdir=str(stage))
            else:
                result = compileall.compile_file(source, quiet=1, legacy=True, stripdir=str(stage))
            if not result:
                raise ValueError(f"Unable to compile {source.name}")
        for source in [*(stage / "core").glob("*.py"), stage / "launch.py", stage / "windows-desktop.py"]:
            source.unlink()
        shutil.copytree(ROOT / "remote/dist", stage / "remote/dist")
        for filename in ("README.md", "LICENSE", "PROGRESS.md", "VERSION"):
            shutil.copyfile(ROOT / filename, stage / filename)
        (stage / "docs").mkdir()
        shutil.copyfile(ROOT / "docs/RELEASES.md", stage / "docs/RELEASES.md")
        for filename, switches in (("Launch.exe", []), ("Kill.exe", ["-DOPENROOM_STOP"])):
            subprocess.run([
                sys.executable, "-m", "ziglang", "c++", "-target", "x86_64-windows-gnu",
                "-municode", "-Wl,--subsystem,windows", "-O2", "-std=c++17", "-fms-extensions",
                "-I", str(include), *switches, "-o", str(stage / filename),
                str(ROOT / "packaging/windows-desktop.cpp"),
                "-lwinhttp", "-lole32", "-lshell32", "-lws2_32", "-luuid",
            ], check=True)
        archive_path = Path(shutil.make_archive(str(args.output.resolve() / name), "zip", stage.parent, stage.name))
        with ZipFile(archive_path) as archive:
            executables = ("Launch.exe", "Kill.exe", "mpd/mpd.exe")
            if archive.testzip() is not None or any(archive.read(name + "/" + exe)[:2] != b"MZ" for exe in executables):
                raise ValueError("Invalid Windows release archive")
        print(archive_path)

if __name__ == "__main__":
    main()
