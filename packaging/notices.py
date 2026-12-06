"""Collect dependency notices without including development dependencies."""
import importlib.metadata
from pathlib import Path
import sys

destination = Path(sys.argv[1])
destination.mkdir(parents=True, exist_ok=True)
for line in Path(__file__).with_name("requirements-release.txt").read_text().splitlines():
    name = line.partition("==")[0]
    try:
        package = importlib.metadata.distribution(name)
    except importlib.metadata.PackageNotFoundError:
        continue
    for entry in package.files or ():
        filename = entry.name.lower()
        if filename.startswith(("license", "copying", "notice", "copyright")):
            (destination / f"{name}-{entry.name}").write_bytes(entry.locate().read_bytes())
license_file = Path(sys.base_prefix) / "lib" / ("python" + sys.version[:4]) / "LICENSE.txt"
if license_file.is_file():
    (destination / "Python-LICENSE.txt").write_bytes(license_file.read_bytes())
