# Use one OpenSSL build for Git's two import names and for the curl CLI.
export PATH=/ucrt64/bin:/usr/bin
export MSYSTEM=UCRT64
export PKG_CONFIG_PATH=/ucrt64/lib/pkgconfig
export CC=gcc
export CFLAGS='-O3 -g0 -DNDEBUG -D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00'
export CPPFLAGS=-I/ucrt64/include
export LDFLAGS='-L/ucrt64/lib -Wl,--no-insert-timestamp'
mkdir "$out/build"
cd "$out/build"
"$out/src/configure" --prefix=/ucrt64 --host=x86_64-w64-mingw32 --build=x86_64-pc-msys \
  --enable-shared --disable-static --disable-debug --disable-curldebug --disable-manual \
  --disable-dependency-tracking --enable-sspi --enable-ldap --enable-ldaps \
  --with-ldap-lib=wldap32 --with-brotli --with-zstd --with-libssh2 --without-nghttp2 \
  --without-nghttp3 --without-ngtcp2 --without-librtmp --with-openssl=/ucrt64
make -j4
make DESTDIR="$out/stage" install
cd "$out/install"
cp "$out/stage/ucrt64/bin/"{curl.exe,libcurl-4.dll} .
strip --strip-unneeded curl.exe libcurl-4.dll
cp libcurl-4.dll libcurl-openssl-4.dll
cp /ucrt64/bin/openssl.exe /ucrt64/etc/ssl/certs/ca-bundle.crt .
cp "$out/src/COPYING" CURL-LICENSE.txt
