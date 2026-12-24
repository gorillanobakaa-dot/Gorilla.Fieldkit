#!/usr/bin/env bash
# Installs the .deb for real in a clean container, uses it as an ordinary person without a network, checks every item of
# fieldkit/method/installer_checklist.yaml, removes it and checks again. Writes {id: true} to $FIELDKIT_CHECKS.
set -u
installer="${FIELDKIT_INSTALLER:?}" version="${FIELDKIT_VERSION:?}"
proven="" failed=0
check() { local id="$1" why="$2"; shift 2; if "$@"; then proven+="${proven:+, }\"$id\": true"; echo "PASS $id"; else failed=1; echo "FAIL $id : $why"; fi; }
stop() { echo "STOPPED: $*"; exit 1; }
desktop=/usr/share/applications/fieldkit.desktop
hicolor=/usr/share/icons/hicolor
home=/opt/person        # a home folder that is nobody's real one
useradd -m -d "$home" ana
own=$home/.local/share/Fieldkit
as_ana() { runuser -u ana -- env HOME=$home HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 PATH=$home/.local/bin:/usr/local/bin:/usr/bin:/bin "$@"; }

# Older copies that would be found first.
for old in $home/.local/bin /usr/local/bin; do mkdir -p $old; printf '#!/bin/sh\necho old\n' > $old/fk; chmod 755 $old/fk; done
chown -R ana: $home

apt-get install -y "$installer" || stop "the install failed"
start=$SECONDS
said="$(as_ana fk --version)" || { cat $home/.local/share/Fieldkit-setup.log; stop "the first start failed"; }
echo "first start: $((SECONDS - start)) s; package $(($(stat -c %s "$installer") / 1048576)) MB; on the disk $(du -sm $own | cut -f1) MB"
[[ "$said" == *"$version"* ]] || stop "the installed program says '$said'"
as_ana fk what shrink a video || stop "the installed program could not search its tools"
new="$(find $home -newer "$installer" -maxdepth 1 -mindepth 1 -printf '%f ')"; echo "new in the person's folder: ${new:-nothing}"

apt-get install -y --no-install-recommends desktop-file-utils >/dev/null
field() { grep -m1 "^$1=" "$desktop" | cut -d= -f2-; }
icons() {
  local s
  for s in 16 32 48 64 128 256; do
    python3 -c 'import struct, sys
head = open(sys.argv[1], "rb").read(24)
sys.exit(head[1:4] != b"PNG" or struct.unpack(">II", head[16:]) != (int(sys.argv[2]),) * 2)' "$hicolor/${s}x$s/apps/fieldkit.png" "$s" || return 1
  done
  [ -s $hicolor/scalable/apps/fieldkit.svg ]
}
menus() { [ "$(field Name)" = Fieldkit ] && [[ "$(field Categories)" == *Utility* ]] && [ "$(field Icon)" = fieldkit ] && ! grep -qE '^(NoDisplay|Hidden)=true' $desktop; }
entry() { [ "$(field Terminal)" = true ] && [ "$(field Exec)" = fk ]; }
first() { [ "$(as_ana sh -c 'command -v fk')" = /usr/bin/fk ] && [ -e "$home/.local/bin/fk.replaced-by-$version" ] && [ -e "/usr/local/bin/fk.replaced-by-$version" ]; }
check usr_bin "the words are not in /usr/bin" test -x /usr/bin/fk -a -x /usr/bin/fieldkit
check desktop_file "$desktop is missing or wrong" desktop-file-validate $desktop
check icons "an icon is missing or has the wrong size" icons
check menus "the entry cannot show in menus" menus
check terminal_entry "the entry does not open in a terminal" entry
check no_shadow_copy "an older copy is found first" first

# An older personal copy moves forward and keeps what the person made.
as_ana sh -c "mkdir -p $own/local && echo mine > $own/local/mine.txt && sed -i 's/^__version__.*/__version__ = \"0.0.1\"/' $own/fieldkit/__init__.py"
[[ "$(as_ana fk --version)" == *"$version"* ]] || stop "a newer package did not move the copy forward"
[ "$(cat $own/local/mine.txt)" = mine ] || stop "an update lost the file of the person"
[ ! -e $own.before ] || stop "an update left the old copy"

apt-get remove -y fieldkit
[ -f $own/local/mine.txt ] || stop "the removal deleted the file of the person"
removed() {
  local left
  left="$(ls -d /usr/bin/fk /usr/bin/fieldkit /usr/lib/fieldkit $desktop $hicolor/*/apps/fieldkit.* 2>/dev/null; find $own -type f ! -path "$own/local/*" ! -path "$own/state/*")"
  [ -z "$left" ] || { echo "$left" | head; return 1; }
}
check remove_clean "files are left after the removal" removed
echo "{$proven}" > "${FIELDKIT_CHECKS:-/dev/null}"
exit $failed
