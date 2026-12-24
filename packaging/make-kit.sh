#!/usr/bin/env bash
# The kit every double-click installer carries: the version's own zip, install.sh / install.ps1 and the few packages the
# lean set needs, so nothing is downloaded on the person's computer. Usage: make-kit.sh ZIP VERSION OUTDIR [pip tags...]
set -euo pipefail
zip="$1" version="$2" out="$3"; shift 3
python="${PYTHON:-python3}"
mkdir -p "$out/wheels"
cp "$zip" "$out/fieldkit.zip"
cp install.sh install.ps1 packaging/fk-launch.sh packaging/fk-remove.sh "$out/"
printf '%s\n' "$version" > "$out/VERSION"
lean="$("$python" -c 'import json; print(" ".join(json.load(open("fieldkit/core/requirements.json", encoding="utf-8"))["lean"]["packages"]).replace("\r", ""))' | tr -d '\r')"
"$python" -m pip download --quiet --only-binary=:all: --dest "$out/wheels" setuptools wheel
if [ $# = 0 ]; then "$python" -m pip download --quiet --only-binary=:all: --dest "$out/wheels" $lean; fi
for tags in "$@"; do       # "3.12 manylinux2014_x86_64": the Python and the system the packages are for
  read -r py platforms <<< "$tags"
  args=(); for p in $platforms; do args+=(--platform "$p"); done
  "$python" -m pip download --quiet --only-binary=:all: --dest "$out/wheels" --python-version "$py" "${args[@]}" $lean
done
ls -l "$out" "$out/wheels"
