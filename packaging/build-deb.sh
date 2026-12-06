#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
project=$(pwd)
version=$(cat VERSION)
output=${1:?Pass an absolute output folder}
python=${PYTHON:-python3}
test -f remote/dist/index.html
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$output" "$work/deb/DEBIAN" "$work/deb/usr/lib" "$work/deb/usr/bin" "$work/deb/usr/share/doc/openroom"
"$python" -m PyInstaller --noconfirm --clean --onedir --name openroom \
  --distpath "$work/frozen" --workpath "$work/pyinstaller" --specpath "$work" \
  --paths "$project" --add-data "$project/remote/dist:remote/dist" \
  --add-data "$project/VERSION:." --hidden-import uvicorn.loops.asyncio --hidden-import uvicorn.protocols.http.h11_impl \
  --hidden-import uvicorn.lifespan.off packaging/launch.py
mv "$work/frozen/openroom" "$work/deb/usr/lib/openroom"
ln -s ../lib/openroom/openroom "$work/deb/usr/bin/openroom"
cp LICENSE "$work/deb/usr/share/doc/openroom/copyright"
cp README.md PROGRESS.md docs/RELEASES.md "$work/deb/usr/share/doc/openroom/"
"$python" packaging/notices.py "$work/deb/usr/share/doc/openroom/third-party"
cat > "$work/deb/DEBIAN/control" <<CONTROL
Package: openroom
Version: $version
Section: sound
Priority: optional
Architecture: amd64
Maintainer: OpenRoom Release <release@openroom.invalid>
Depends: libc6 (>= 2.36), libgcc-s1, zlib1g
Suggests: mpd
Description: Self-hosted music server remote and room calibration
 OpenRoom controls MPD and includes a responsive browser interface.
CONTROL
dpkg-deb --root-owner-group --build "$work/deb" "$output/openroom_${version}_amd64.deb"
