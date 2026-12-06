"""Create a standalone Windows updater from a finished Windows release."""
import argparse
import hashlib
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

root = Path(__file__).resolve().parents[1]

def build(payload, output):
    version = (root / "VERSION").read_text().strip()
    prefix = f"OpenRoom-{version}-windows-x64/"
    with tempfile.TemporaryDirectory() as work, ZipFile(payload) as release:
        stage = Path(work)
        for name in release.namelist():
            if name.startswith(prefix + "runtime/") and not name.endswith("/"):
                target = stage / name.removeprefix(prefix)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(release.read(name))
        assert (stage / "runtime/pythonw.exe").is_file()
        with payload.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        script = (root / "packaging/updater.py").read_text().replace('PAYLOAD_SHA256 = ""', f'PAYLOAD_SHA256 = "{checksum}"')
        (stage / "updater.py").write_text(script)
        py_compile.compile(str(stage / "updater.py"), cfile=str(stage / "updater.pyc"), doraise=True)
        subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu",
                        "-municode", "-Wl,--subsystem,windows", "-O2", "-o", str(stage / "Update.exe"),
                        str(root / "packaging/windows-updater.c")], check=True)
        name = f"OpenRoom-{version}-windows-updater"
        with ZipFile(output / (name + ".zip"), "w", ZIP_DEFLATED) as archive:
            for path in (stage / "runtime").rglob("*"):
                if path.is_file():
                    archive.write(path, name + "/" + path.relative_to(stage).as_posix())
            for leaf in ("Update.exe", "updater.pyc"):
                archive.write(stage / leaf, name + "/" + leaf)
            archive.write(payload, name + "/OpenRoom-update.zip", compress_type=ZIP_STORED)
            archive.writestr(name + "/INSTALL.txt", "Extract outside your existing OpenRoom folder. Close OpenRoom. Run Update.exe and select the original folder containing Launch.exe. A backup is left beside it.\n")
        with ZipFile(output / (name + ".zip")) as archive:
            assert archive.testzip() is None
            assert archive.read(name + "/Update.exe")[:2] == b"MZ"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payload", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.payload, args.output)
