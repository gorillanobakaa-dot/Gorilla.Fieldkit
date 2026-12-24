#!/usr/bin/env bash
# Builds fieldkit_VERSION_amd64.deb. Usage: packaging/linux/build-deb.sh KIT VERSION OUTDIR (from the repository root)
set -euo pipefail
kit="$1" version="$2" out="$3"
root="$(mktemp -d)"; trap 'rm -r "$root"' EXIT
chmod 755 "$root"
install -Dm644 -t "$root/usr/lib/fieldkit" "$kit/fieldkit.zip" "$kit/VERSION" "$kit/install.sh" "$kit/fk-remove.sh"
install -Dm644 -t "$root/usr/lib/fieldkit/wheels" "$kit"/wheels/*.whl
install -Dm755 "$kit/fk-launch.sh" "$root/usr/bin/fk"
install -Dm755 "$kit/fk-launch.sh" "$root/usr/bin/fieldkit"
install -Dm644 -t "$root/usr/share/applications" packaging/linux/fieldkit.desktop
for size in 16 32 48 64 128 256; do
  install -Dm644 "packaging/icons/fieldkit-$size.png" "$root/usr/share/icons/hicolor/${size}x$size/apps/fieldkit.png"
done
mkdir -p "$root/usr/share/icons/hicolor/scalable/apps"    # a painting has no honest vector form: the .svg holds the picture
printf '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 512 512"><image width="512" height="512" xlink:href="data:image/png;base64,%s"/></svg>\n' \
  "$(base64 -w0 packaging/icons/fieldkit-512.png)" > "$root/usr/share/icons/hicolor/scalable/apps/fieldkit.svg"
install -Dm644 LICENSE "$root/usr/share/doc/fieldkit/copyright"
mkdir "$root/DEBIAN"
cat > "$root/DEBIAN/control" <<EOF
Package: fieldkit
Version: $version
Architecture: amd64
Maintainer: Gorilla.Fieldkit <gorillanobakaa-dot@users.noreply.github.com>
Section: utils
Priority: optional
Installed-Size: $(du -sk "$root/usr" | cut -f1)
Depends: python3 (>= 3.11), python3-venv, curl, hicolor-icon-theme
Homepage: https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit
Description: a menu that finds the right tool for what you want to do
 Type fk, or open Fieldkit from the menu of applications. The first start sets
 it up in your own folder, without a download. No telemetry.
EOF
{ printf '#!/bin/sh\nset -e\n'; sed "s/@VERSION@/$version/" packaging/linux/postinst; } > "$root/DEBIAN/postinst"
cp packaging/linux/prerm "$root/DEBIAN/prerm"
chmod 755 "$root/DEBIAN/postinst" "$root/DEBIAN/prerm"
mkdir -p "$out"
dpkg-deb --root-owner-group --build "$root" "$out/fieldkit_${version}_amd64.deb"
