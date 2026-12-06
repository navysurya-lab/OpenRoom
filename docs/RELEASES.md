# OpenRoom releases

Release source comes from a Git tag. Update VERSION and the frontend package version together, run the tests, build the Debian package first, then build the Windows package and archive the tagged source. Do not put secrets, virtual environments, music files, databases or dependency caches into Git or release archives. Windows packages ship a private MPD. Debian packages use the distribution MPD package. CamillaDSP remains a separate installation.

## Build

Use Debian 12 amd64 with Python 3.13, binutils, dpkg, NSIS 3 and Node 22. From the repository root:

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

- Debian 12 amd64 or compatible newer systems: install with `sudo apt install ./openroom_0.5.6_amd64.deb`, run `openroom`, and browse to `http://127.0.0.1:8765`. APT installs MPD as a required dependency. Configure the distribution MPD music directory and output before scanning. The Debian 12 ZIP also contains the upstream MPD .deb for convenience.
- Windows x64: extract the entire archive and start `Launch.exe`. Choose your local music folder on first launch. The app opens an embedded window using the installed Microsoft Edge WebView2 Evergreen Runtime. Close the window to stop managed playback. Use `Kill.exe` if the instance hangs. The bundled launcher is unsigned and has not been tested on a physical Windows machine.
- Packaged Core data defaults to the operating system's per-user data directory. Set `OPENROOM_DB` for a different location.

## Windows setup and updates

- **Portable ZIP:** Extract it and run `Launch.exe`. This edition creates no installation registration. OpenRoom still uses per-user settings and data on that PC.
- **Install:** Open the Setup and Update executable, select Install a new copy, and choose a new or empty folder. It installs for the current Windows user, without elevation, and records each install location and version under `HKCU\Software\OpenRoom\Installations`. The default folder is `%LOCALAPPDATA%\Programs\OpenRoom`.
- **Update:** Close OpenRoom, run the same executable from outside the OpenRoom folder, and select Update an existing copy. Choose a registered installation by version and path, or browse to `Launch.exe` for a portable copy, including older releases. Each run upgrades the selected copy in place, leaves a backup beside it, and refreshes its registry version if it was registered.
- The Setup and Update executable embeds the application and runtime. Both editions use the Microsoft Edge WebView2 Evergreen Runtime already installed on Windows when the app launches.

A new Windows installation or a registered upgrade creates a per-user Start menu shortcut to the selected copy. Check **Create a desktop shortcut** to put a shortcut on the desktop too. If you leave it unchecked, any existing desktop shortcut is kept.


## GitHub distribution and updates

Publish official releases to the public navysurya-lab/OpenRoom repository. Push the release commit and its tag, then publish the Windows Setup and Update executable, portable Windows ZIP, Debian package, and source ZIP on that GitHub release. Attach the setup executable and bare Debian package under their generated filenames so OpenRoom can match them by platform and version.

OpenRoom checks the official repository by default. To use another repository, set `repository: owner/OpenRoom` in `config/updates-config.yml`. For a private repository, add a read-only GitHub token with access to that repository's contents, or supply it in `OPENROOM_GITHUB_TOKEN`. If a repository is already configured via the environment, `OPENROOM_GITHUB_REPO` takes precedence. Packaged apps check at startup, download the matching package, and verify its SHA-256 against GitHub before offering installation. On Windows, approve the update and close OpenRoom within 60 seconds. The setup executable updates the copy you opened. On Debian, approve the update with your desktop package manager.

### AppImage and macOS

Build the Linux x86-64 AppImage from the completed Debian package with
`packaging/build-appimage.sh release/openroom_$(cat VERSION)_amd64.deb "$PWD/release/OpenRoom-$(cat VERSION)-x86_64.AppImage"`.
Install MPD from your distribution and configure its output first. The AppImage
uses the system MPD and requires a glibc-based x86-64 distribution compatible
with the build host. If FUSE is unavailable, launch with `--appimage-extract-and-run`.
The AppImage opens the web interface in your default browser. Use `--server-only`
to start the Core without opening the browser.

The macOS workflow builds separate Intel and Apple Silicon app bundles using
native runners. It smoke-tests the packaged Core before uploading each ZIP.
The bundles are ad hoc signed and require an existing MPD installation and
configuration. OpenRoom does not bundle the experimental Windows DSP component.
