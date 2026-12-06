# OpenRoom releases

Release source comes from a Git tag. Update VERSION and the frontend package version together, run the tests, build the Debian package first, then build the Windows package and archive the tagged source. Do not put secrets, virtual environments, music files, databases or dependency caches into Git or release archives. MPD and CamillaDSP remain separate installations.

## Build

Use Debian 12 amd64 with Python 3.13, binutils, dpkg and Node 22. From the repository root:

```sh
python3.13 -m venv .venv
.venv/bin/pip install -r packaging/requirements-release.txt pyinstaller ziglang
(cd remote && npm ci && npm run build)
PYTHON="$PWD/.venv/bin/python" packaging/build-deb.sh "$PWD/release"
.venv/bin/python packaging/build-windows.py release
.venv/bin/pip install pytest httpx
.venv/bin/python -m pytest
version="$(cat VERSION)"
git archive --format=zip --prefix="openroom-$version/" --output="release/OpenRoom-$version-source.zip" "v$version"
git bundle create "release/OpenRoom-$version.git.bundle" --all
```

The Debian package includes the frozen Core and built web application. Verify the package after extracting it with `dpkg-deb -x` and launching `usr/bin/openroom` from the extracted tree before installing it system-wide.

The Windows package includes a cross-compiled PE launcher, CPython bytecode, target-specific wheels and the official Windows x64 embeddable runtime, pinned by SHA-256. The runtime and launcher do not require system Python. The portable release is for x64 Windows. Test startup, navigation and playback commands on a Windows machine when one is available. Keep the release claim aligned with the environments actually exercised.

## Run

- Debian 12 amd64 or compatible newer systems: install with `sudo apt install ./openroom_0.2.0_amd64.deb`, run `openroom`, and browse to `http://127.0.0.1:8765`. Set up MPD separately.
- Windows x64: extract the entire archive, start `OpenRoom.exe`, and browse to `http://127.0.0.1:8765`. Use a reachable MPD instance on your private network, configured through `OPENROOM_ZONES`. The Windows build is a controller and calibration server. DAC output remains on the MPD host.
- Packaged Core data defaults to the operating system's per-user data directory. Set `OPENROOM_DB` for a different location.
