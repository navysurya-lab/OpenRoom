#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
project=$(pwd)
output=${1:?Pass an absolute output directory}
python=${PYTHON:-python3}
version=$(cat VERSION)
architecture=$(uname -m)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
app="$work/OpenRoom.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources" "$output"
"$python" -m PyInstaller --noconfirm --clean --onedir --name openroom \
    --distpath "$work/frozen" --workpath "$work/build" --specpath "$work" \
    --paths "$project" --add-data "$project/remote/dist:remote/dist" \
    --add-data "$project/VERSION:." --hidden-import uvicorn.loops.asyncio \
    --hidden-import uvicorn.protocols.http.h11_impl --hidden-import uvicorn.lifespan.off packaging/launch.py
mv "$work/frozen/openroom" "$app/Contents/Resources/"
cat > "$app/Contents/MacOS/OpenRoom" <<'RUN'
#!/bin/sh
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/../Resources" && pwd)
if [ "${1:-}" != "--server-only" ]; then
    (
        port=${OPENROOM_PORT:-8765}
        for attempt in $(seq 1 40); do
            if curl -fs "http://127.0.0.1:$port/openapi.json" >/dev/null 2>&1; then
                open "http://127.0.0.1:$port/"
                break
            fi
            sleep 0.25
        done
    ) &
fi
exec "$root/openroom/openroom"
RUN
chmod +x "$app/Contents/MacOS/OpenRoom"
cat > "$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key><string>OpenRoom</string>
  <key>CFBundleIdentifier</key><string>io.github.navysurya-lab.openroom</string>
  <key>CFBundleName</key><string>OpenRoom</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$version</string>
  <key>CFBundleVersion</key><string>$version</string>
</dict>
</plist>
PLIST
cp LICENSE "$app/Contents/Resources/"
"$python" packaging/notices.py "$app/Contents/Resources/third-party"
codesign --force --sign - "$app"
ditto -c -k --sequesterRsrc --keepParent "$app" "$output/OpenRoom-$version-macos-$architecture.zip"
