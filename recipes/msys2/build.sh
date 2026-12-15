# Sourced by recipes/build.sh, with the patched source as the current directory.
test "$(gcc -dumpmachine)" = x86_64-pc-cygwin
grep -q 'aves_appcontainer' winsup/cygwin/mm/shared.cc
grep -q 'aves_guarded_identity' winsup/cygwin/sec/helper.cc
export SOURCE_DATE_EPOCH=1789224001
# COFF has no ELF init/fini arrays. Avoid a misleading readelf probe in newlib.
export newlib_cv_initfinit_array=no
(cd winsup && ./autogen.sh)
mkdir "$out/build"
cd "$out/build"
# Keep compiler diagnostics relative to the source tree, even in newlib.
flags="-O2 -g0 -ffile-prefix-map=$out=/usr/src/msys2-runtime"
"$out/src/configure" --prefix=/usr --build=x86_64-pc-cygwin --sysconfdir=/etc \
  --disable-doc --disable-dumper --with-msys2-runtime-commit="$revision" \
  CFLAGS="$flags" CXXFLAGS="$flags" \
  CFLAGS_FOR_TARGET="$flags" CXXFLAGS_FOR_TARGET="$flags"
make -j4 all-target-newlib configure-target-winsup
grep -Fxq '/* #undef _HAVE_INITFINI_ARRAY */' x86_64-pc-cygwin/newlib/newlib.h
cygwin=x86_64-pc-cygwin/winsup/cygwin
make -j4 -C "$cygwin" child_info_magic.h shared_info_magic.h globals.h localtime.patched.c
make -j4 -C "$cygwin" new-msys-2.0.dll
dll="$cygwin/new-msys-2.0.dll"
strings "$dll" > "$out/messages"
for marker in 'query AppContainer identity' 'read private pipe DACL' 'open guarded MSYS namespace'; do
  grep -Fq "Aves: cannot $marker" "$out/messages"
done
install -Dm755 "$dll" "$out/install/usr/bin/msys-2.0.dll"
