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
