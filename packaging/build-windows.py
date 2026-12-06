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
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PYTHON_VERSION = "3.13.14"
RUNTIME_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embeddable-amd64.zip"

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
        bundle = Path(temporary) / "runtime.zip"
        urllib.request.urlretrieve(RUNTIME_URL, bundle)
        with bundle.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != args.runtime_sha256.lower():
            raise ValueError("Windows runtime archive SHA-256 did not match the pinned release")
        with ZipFile(bundle) as archive:
            archive.extractall(runtime)
        (runtime / "python313._pth").write_text("python313.zip\n.\n..\n../vendor\n")
        subprocess.run([
            sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
            "--target", str(stage / "vendor"), "--platform", "win_amd64", "--python-version", "3.13",
            "--only-binary=:all:", "--no-compile", "-r", str(ROOT / "packaging/requirements-release.txt"),
            "colorama==0.4.6",
        ], check=True)
        shutil.copytree(ROOT / "core", stage / "core", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(ROOT / "packaging/launch.py", stage / "launch.py")
        for source in (stage / "core", stage / "launch.py"):
            if source.is_dir():
                result = compileall.compile_dir(source, quiet=1, legacy=True, stripdir=str(stage))
            else:
                result = compileall.compile_file(source, quiet=1, legacy=True, stripdir=str(stage))
            if not result:
                raise ValueError(f"Unable to compile {source.name}")
        for source in [*(stage / "core").glob("*.py"), stage / "launch.py"]:
            source.unlink()
        shutil.copytree(ROOT / "remote/dist", stage / "remote/dist")
        for filename in ("README.md", "LICENSE", "PROGRESS.md", "VERSION"):
            shutil.copyfile(ROOT / filename, stage / filename)
        (stage / "docs").mkdir()
        shutil.copyfile(ROOT / "docs/RELEASES.md", stage / "docs/RELEASES.md")
        subprocess.run([
            sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu",
            "-municode", "-O2", "-o", str(stage / "OpenRoom.exe"), str(ROOT / "packaging/windows-launcher.c"),
        ], check=True)
        archive_path = Path(shutil.make_archive(str(args.output.resolve() / name), "zip", stage.parent, stage.name))
        with ZipFile(archive_path) as archive:
            if archive.testzip() is not None or archive.read(name + "/OpenRoom.exe")[:2] != b"MZ":
                raise ValueError("Invalid Windows release archive")
        print(archive_path)

if __name__ == "__main__":
    main()
