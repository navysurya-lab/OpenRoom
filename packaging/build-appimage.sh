#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
package=${1:?Pass the OpenRoom Debian package}
output=${2:?Pass the output AppImage path}
tool=${APPIMAGETOOL:-appimagetool}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
appdir="$work/OpenRoom.AppDir"
dpkg-deb -x "$package" "$appdir"
cp remote/public/icon-512.png "$appdir/openroom.png"
cat > "$appdir/openroom.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=OpenRoom
Comment=Music library and room calibration
Exec=AppRun
Icon=openroom
Terminal=false
Categories=AudioVideo;Audio;Player;
DESKTOP
cat > "$appdir/AppRun" <<'RUN'
#!/bin/sh
set -eu
appdir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
if [ "${1:-}" != "--server-only" ] && command -v xdg-open >/dev/null 2>&1; then
    (
        port=${OPENROOM_PORT:-8765}
        for attempt in $(seq 1 40); do
            if curl -fs "http://127.0.0.1:$port/openapi.json" >/dev/null 2>&1; then
                xdg-open "http://127.0.0.1:$port/"
                break
            fi
            sleep 0.25
        done
    ) &
fi
exec "$appdir/usr/lib/openroom/openroom"
RUN
chmod +x "$appdir/AppRun"
ARCH=x86_64 VERSION="$(cat VERSION)" "$tool" "$appdir" "$output"
