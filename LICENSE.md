# Licensing

The MIT license below applies to the original build scripts, workflow, test
programs and documentation in this repository. It does not relicense the
upstream programs, their patches, third-party libraries or bundled data.

## MIT License

Copyright (c) 2026 git-for-appcontainer contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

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
