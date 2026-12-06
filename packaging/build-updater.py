"""Build the standalone Windows Setup and Update executable from the portable ZIP."""
import argparse
import hashlib
import os
from pathlib import Path
import py_compile
import subprocess
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def build(payload, output):
    version = (ROOT / "VERSION").read_text().strip()
    prefix = f"OpenRoom-{version}-windows-x64/"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work, ZipFile(payload) as release:
        stage = Path(work)
        for entry in release.infolist():
            if not entry.filename.startswith(prefix + "runtime/") or entry.is_dir():
                continue
            relative = Path(entry.filename.removeprefix(prefix))
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("Invalid bundled runtime filename")
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(release.read(entry))
        if not (stage / "runtime/pythonw.exe").is_file():
            raise ValueError("The portable package is missing pythonw.exe")
        with payload.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        source = (ROOT / "packaging/updater.py").read_text()
        source = source.replace('PAYLOAD_SHA256 = ""', f'PAYLOAD_SHA256 = "{checksum}"')
        script = stage / "setup.py"
        script.write_text(source)
        py_compile.compile(str(script), cfile=str(stage / "setup.pyc"), dfile="setup.py", doraise=True)
        target = output / f"OpenRoom-{version}-Setup-and-Update.exe"
        subprocess.run([
            os.environ.get("MAKENSIS", "makensis"), "-V2", "-NOCD",
            f"-DRELEASE_VERSION={version}", f"-DSTAGE={stage}",
            f"-DPAYLOAD={payload.resolve()}", f"-DOUTPUT={target.resolve()}",
            str(ROOT / "packaging/windows-setup.nsi"),
        ], check=True)
        with target.open("rb") as executable:
            if executable.read(2) != b"MZ":
                raise ValueError(f"Invalid Windows executable: {target}")
        print(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payload", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.payload, args.output)
