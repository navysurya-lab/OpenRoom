# OpenRoom releases

Release source comes from a Git tag. Update VERSION and the frontend package version together, run the tests, build the Debian package first, then build the Windows package and archive the tagged source. Do not put secrets, virtual environments, music files, databases or dependency caches into Git or release archives. Windows packages ship a private MPD. Debian packages use the distribution MPD package. CamillaDSP remains a separate installation.

## Build

Use Debian 12 amd64 with Python 3.13, binutils, dpkg and Node 22. From the repository root:

```sh
python3.13 -m venv .venv
.venv/bin/pip install -r packaging/requirements-release.txt pyinstaller ziglang
(cd remote && npm ci && npm run build)
PYTHON="$PWD/.venv/bin/python" packaging/build-deb.sh "$PWD/release"
.venv/bin/python packaging/build-windows.py release
.venv/bin/python packaging/build-updater.py release/OpenRoom-$(cat VERSION)-windows-x64.zip release
.venv/bin/pip install pytest httpx
.venv/bin/python -m pytest
version="$(cat VERSION)"
git archive --format=zip --prefix="openroom-$version/" --output="release/OpenRoom-$version-source.zip" "v$version"
git bundle create "release/OpenRoom-$version.git.bundle" --all
```

The Debian package includes the frozen Core and built web application. Verify the package after extracting it with `dpkg-deb -x` and launching `usr/bin/openroom` from the extracted tree before installing it system-wide.

The Windows package includes cross-compiled Launch.exe and Kill.exe, the official MPD 0.25.1 Windows binary and its upstream source archive, WebView2Loader.dll, CPython bytecode, target-specific wheels and the official Windows x64 embeddable runtime, pinned by SHA-256. The runtime and launcher do not require system Python. The portable release is for x64 Windows. Test startup, navigation and playback commands on a Windows machine when one is available. Keep the release claim aligned with the environments actually exercised.

## Run

- Debian 12 amd64 or compatible newer systems: install with `sudo apt install ./openroom_0.4.0_amd64.deb`, run `openroom`, and browse to `http://127.0.0.1:8765`. APT installs MPD as a required dependency. Configure the distribution MPD music directory and output before scanning. The Debian 12 ZIP also contains the upstream MPD .deb for convenience.
- Windows x64: extract the entire archive and start `Launch.exe`. Choose your local music folder on first launch. The app opens an embedded window using the installed Microsoft Edge WebView2 Evergreen Runtime. Close the window to stop managed playback. Use `Kill.exe` if the instance hangs. The bundled launcher is unsigned and has not been tested on a physical Windows machine.
- Packaged Core data defaults to the operating system's per-user data directory. Set `OPENROOM_DB` for a different location.
