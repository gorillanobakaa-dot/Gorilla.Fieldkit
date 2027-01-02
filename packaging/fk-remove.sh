#!/bin/sh
# Takes one person's copy of Fieldkit away: what it added outside its folder first, then its own files. The person's own
# folders stay and are named. Usage: fk-remove.sh [FOLDER]   (run as that person)
set -u
home="${1:-$HOME/.local/share/Fieldkit}"
[ -f "$home/fieldkit/core/doctor.py" ] || exit 0           # not Fieldkit's folder: nothing is touched
py="$home/.venv/bin/python"
# The removal of a package starts this as the person, outside their session: systemd is reached through this folder. What
# is already set belongs to whoever typed the removal, and with it every timer stayed (first new Linux, 2 January 2027).
run="/run/user/$(id -u)"; [ -d "$run" ] && export XDG_RUNTIME_DIR="$run" && unset DBUS_SESSION_BUS_ADDRESS
if [ -x "$py" ]; then
  for undo in "portable remove" "find --shortcut --remove" "rules uninstall"; do
    (cd "$home" && "$py" -m fieldkit $undo) >/dev/null 2>&1 </dev/null || true
  done
fi
for part in "$home"/* "$home"/.[!.]*; do
  case "${part##*/}" in state|local) ;; *) rm -rf "$part" ;; esac
done
rm -f "$HOME/.local/share/Fieldkit-setup.log"
rmdir "$home/state" "$home/local" "$home" 2>/dev/null || true
[ -d "$home" ] && echo "Your own Fieldkit files stay here: $home"
exit 0
