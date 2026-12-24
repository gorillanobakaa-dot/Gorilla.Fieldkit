#!/bin/bash
# Builds fieldkit-VERSION-mac-10.13.pkg on a Mac. Usage: packaging/macos/build-pkg.sh KIT VERSION OUTDIR (from the root)
set -euo pipefail
kit="$1" version="$2" out="$3" mac=packaging/macos
work="$(mktemp -d)"; trap 'rm -r "$work"' EXIT
app="$work/root/Applications/Fieldkit.app/Contents"
mkdir -p "$app/MacOS" "$app/Resources/kit" "$work/scripts" "$work/pages" "$out"
sed "s/@VERSION@/$version/" "$mac/Info.plist" > "$app/Info.plist"
install -m 755 "$mac/Fieldkit" "$app/MacOS/Fieldkit"
install -m 644 LICENSE "$app/Resources/"
mkdir "$work/fieldkit.iconset"
for size in 16 32 128 256; do
  cp "packaging/icons/fieldkit-$size.png" "$work/fieldkit.iconset/icon_${size}x$size.png"
  cp "packaging/icons/fieldkit-$((size * 2)).png" "$work/fieldkit.iconset/icon_${size}x$size@2x.png"
done
iconutil --convert icns --output "$app/Resources/fieldkit.icns" "$work/fieldkit.iconset"
install -m 755 "$mac/fk-uninstall" "$app/Resources/"
cp -R "$kit"/. "$app/Resources/kit/"
rm "$app/Resources/kit/install.ps1"
"${PYTHON:-python3}" "$mac/own_python.py" "$app/Resources/kit/python"
for n in fk fieldkit; do install -m 755 "$kit/fk-launch.sh" "$app/Resources/kit/$n"; done
rm "$app/Resources/kit/fk-launch.sh"
printf '#!/bin/sh\nexec "$HOME/.local/bin/fk"\n' > "$app/Resources/Open Fieldkit.command"
chmod 755 "$app/Resources/Open Fieldkit.command"
sed "s/@VERSION@/$version/" "$mac/postinstall" > "$work/scripts/postinstall"
chmod 755 "$work/scripts/postinstall"
pkgbuild --analyze --root "$work/root" "$work/parts.plist"
plutil -replace 0.BundleIsRelocatable -bool NO "$work/parts.plist"    # else an older copy elsewhere is replaced instead
pkgbuild --root "$work/root" --component-plist "$work/parts.plist" --scripts "$work/scripts" --install-location / \
  --identifier io.github.gorillanobakaa-dot.fieldkit --version "$version" "$work/part.pkg"
cp "$mac/welcome.txt" "$mac/done.txt" "$work/pages/"
sed "s/@VERSION@/$version/" "$mac/distribution.xml" > "$work/distribution.xml"
productbuild --distribution "$work/distribution.xml" --resources "$work/pages" --package-path "$work" "$out/fieldkit-$version-mac-10.13.pkg"
