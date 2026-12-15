# The UCRT toolchain and the matching DLLs must travel together.
export PATH=/ucrt64/bin:/usr/bin
export MSYSTEM=MINGW64
# MSYS otherwise translates these two compile-time defaults to the absolute
# SDK checkout. Git for Windows resolves its actual prefix and shell at runtime.
export MSYS2_ARG_CONV_EXCL='-DSHELL_PATH=;-DFALLBACK_RUNTIME_PREFIX='
export SOURCE_DATE_EPOCH=1761595879
test "$(gcc -dumpmachine)" = x86_64-w64-mingw32
grep -q 'aves_final_path' compat/mingw.c
grep -q 'mingw_is_appcontainer' path.c
grep -q 'mingw_is_appcontainer' setup.c
options=(uname_S=MINGW uname_R=3.6.5 MSYSTEM=MINGW64 prefix=/mingw64
  GIT_VERSION="$revision" CURLDIR=/ucrt64 EXPATDIR=/ucrt64 ICONVDIR=/ucrt64
  LIBPCREDIR=/ucrt64 USE_MIMALLOC= NO_INSTALL_HARDLINKS=YesPlease NO_RUST=YesPlease
  'CFLAGS=-O2 -g0 -D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00'
  'LDFLAGS=-L/ucrt64/lib')
make -j4 "${options[@]}" all
make "${options[@]}" DESTDIR="$out/install" install
dest="$out/install/mingw64"
libs="$dest/bin"
helpers="$dest/libexec/git-core"
licenses="$dest/share/licenses"
mkdir -p "$libs" "$licenses/aves-git"
cp /ucrt64/bin/{libcurl-4,libcurl-openssl-4}.dll "$libs/"
cp -R /ucrt64/share/licenses/. "$licenses/"
cp COPYING "$licenses/aves-git/"
# Include dynamically loaded helpers and resolve the transitive UCRT dependencies.
# Only SDK libraries can enter this directory. Windows system DLLs stay on Windows.
system_dir=$(cygpath -S)
declare -A visited=()
mapfile -d '' queue < <(find "$dest" -type f \( -iname '*.exe' -o -iname '*.dll' \) -print0)
for ((i=0; i<${#queue[@]}; ++i)); do
  objdump -p "${queue[i]}" > "$out/pe-info"
  while IFS= read -r name; do
    key=${name,,}
    if [[ -n "${visited[$key]+found}" ]]; then continue; fi
    visited[$key]=1
    if [[ -f "/ucrt64/bin/$name" ]]; then
      cp "/ucrt64/bin/$name" "$libs/"
      pkg=$(pacman -Qqo "/ucrt64/bin/$name")
      printf '%s\t%s\n' "$name" "$(pacman -Q "$pkg")" >> "$licenses/aves-git/dependencies.tsv"
      queue+=("$libs/$name")
    elif [[ ! -f "$system_dir/$name" && "$key" != api-ms-win-*.dll && "$key" != ext-ms-win-*.dll ]]; then
      echo "Unresolved dependency: $name" >&2
      exit 1
    fi
  done < <(sed -n 's/^[[:space:]]*DLL Name: //p' "$out/pe-info" | tr -d '\r')
done
cp "$libs"/*.dll "$helpers/"
test -s "$helpers/git-remote-https.exe"
test -s "$helpers/git-http-backend.exe"
test -s "$helpers/git-send-email"
test -s "$libs/gitk"
