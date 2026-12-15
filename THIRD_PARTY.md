# Licensing and third-party notices

The [MIT license](LICENSE) applies to the original build scripts, workflow, test
programs and documentation in this repository. It does not relicense the
upstream programs, their patches, third-party libraries or bundled data.

## Upstream components

* Git for Windows and the patches in `recipes/git` follow Git's licensing
  terms. See [Git COPYING](LICENSES/git-COPYING) and individual source headers.
* The MSYS2 runtime patches modify Cygwin sources under `winsup/cygwin`.
  See the [Cygwin licensing notice](LICENSES/msys2-CYGWIN_LICENSE),
  [LGPL](LICENSES/msys2-COPYING.LIB), [GPL](LICENSES/msys2-COPYING)
  and individual source headers.
* curl retains its [license](LICENSES/curl-COPYING).
* SDK libraries and data files retain their respective notices. The recipe
  copies SDK license files to `mingw64/share/licenses`. Consult the per-file
  notices in the upstream source trees and the package inventory when
  preparing a redistribution.

## Corresponding source material

Distribute `sources.zip` and `library-sources.zip` with the overlay. The former
includes the upstream Git, MSYS2 runtime and curl sources, patch series and
build scripts. The latter contains the SDK library inputs listed in
[the source index](recipes/library-sources.json). It includes the signed MSYS2
source packages and the OpenSSL sources with the Git for Windows packaging
recipe. The index pins each file by URL and SHA-256. Check the SDK package
versions in `recipes/build-packages.txt` before updating it.

Use the appropriate PKGBUILD from the corresponding source package to
rebuild a library for UCRT64. The overlay uses dynamic libraries. Its
`mingw64/share/licenses/aves-git/dependencies.tsv` maps SDK library files to
package versions. The root certificate bundle comes from the SDK's
ca-certificates package.
