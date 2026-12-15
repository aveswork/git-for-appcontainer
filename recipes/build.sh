#!/usr/bin/env bash
# Run inside a disposable Git for Windows SDK. The system Git is never an install target.
set -euo pipefail
export PATH=/usr/bin:/opt/bin:/ucrt64/bin
export LC_ALL=C.UTF-8
recipe=$(cd "$(dirname "$0")" && pwd -P)
component=$1
archive=$2
out=$3
revision=$4
shift 4
case "$component" in
  git|msys2|curl) ;;
  *) echo "Unknown component" >&2; exit 2 ;;
esac
test ! -e "$out"
mkdir -p "$out/src" "$out/install"
pacman -Q > "$out/packages.txt"
cmp "$recipe/build-packages.txt" "$out/packages.txt"
case "$component" in
  git) tar --exclude=RelNotes -xzf "$archive" -C "$out/src" ;;
  msys2) tar -xzf "$archive" -C "$out/src" ;;
  curl) tar -xJf "$archive" -C "$out/src" --strip-components=1 ;;
esac
cd "$out/src"
# A parent checkout can cause git apply --no-index to skip every path.
for patch in "$@"; do
  for mode in --check --apply; do
    GIT_CEILING_DIRECTORIES="$(cygpath -w "$out")" \
      /ucrt64/bin/git -c core.autocrlf=false apply --no-index "$mode" "$patch"
  done
done
source "$recipe/$component/build.sh"
