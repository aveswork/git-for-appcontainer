"""Source packages for third-party libraries shipped in the Windows overlay."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import tempfile

from .sources import RECIPES, WORK, checked, digest, request, require
from .windows import inventory

INDEX = RECIPES / "library-sources.json"
CA_PACKAGE = "mingw-w64-ucrt-x86_64-ca-certificates"
MSYS = "https://repo.msys2.org/mingw/sources/"
ORIGINS = (MSYS, "https://raw.githubusercontent.com/git-for-windows/MINGW-packages/",
           "https://github.com/openssl/openssl/releases/download/")


def validate_index(sdk_commit):
    index = json.loads(INDEX.read_bytes())
    require(index["sdk"] == sdk_commit, "Review the library sources for the new SDK")
    installed = inventory((RECIPES / "build-packages.txt").read_text())
    require(CA_PACKAGE in index["packages"] and
            all(installed.get(k) == v for k, v in index["packages"].items()),
            "Library source versions differ from SDK inventory")
    paths = set()
    for entry in index["archives"]:
        name = checked(entry["path"], r"(openssl|msys2)/[a-zA-Z0-9_.+-]+", "source path")
        url = entry["url"]
        require(name.casefold() not in paths and Path(name).name not in (".", "..")
                and url.startswith(ORIGINS) and not any(c in url for c in ("?", "#", ".."))
                and url.endswith("/" + Path(name).name), "Unexpected library source")
        checked(entry["sha256"], "[0-9a-f]{64}", "library source digest")
        paths.add(name.casefold())
    for package, version in index["packages"].items():
        base = package.removeprefix("mingw-w64-ucrt-x86_64-")
        if base == "openssl":
            require({"openssl/pkgbuild", f"openssl/openssl-{version.split('-')[0]}.tar.gz"} <= paths,
                    "Missing OpenSSL source or recipe")
        else:
            base = {"gettext-runtime": "gettext", "libssh2-wincng": "libssh2"}.get(base, base)
            src = f"msys2/mingw-w64-{base}-{version}.src.tar.zst"
            require({src, src + ".sig"} <= paths, f"Missing source package: {package}")
    return index


def download(entry):
    folder = WORK / "library-sources"
    folder.mkdir(exist_ok=True)
    sha = entry["sha256"]
    output = folder / sha
    require(output.resolve() == output, "Redirected library cache")
    if not output.exists():
        url = entry["url"]
        try:
            data = request(url, 96 * 1024 * 1024)
        except OSError:
            if not url.startswith(MSYS):
                raise
            data = request(url.replace(MSYS, "https://mirror.msys2.org/mingw/sources/"),
                           96 * 1024 * 1024)
        require(hashlib.sha256(data).hexdigest() == sha, f"Wrong digest for {entry['path']}")
        with tempfile.TemporaryDirectory(dir=folder) as staging:
            tmp = Path(staging) / "download"
            tmp.write_bytes(data)
            os.replace(tmp, output)
    require(digest(output) == sha, f"Changed library cache for {entry['path']}")
    return entry["path"], output


def library_sources(runtime, sdk_commit):
    index = validate_index(sdk_commit)
    versions = index["packages"]
    records = runtime / "mingw64/share/licenses/aves-git/dependencies.tsv"
    seen = set()
    for line in records.read_text().splitlines():
        dll, package, version = line.split()
        require(versions.get(package) == version and (runtime / "mingw64/bin" / dll).is_file(),
                f"Unlisted SDK library: {package}")
        seen.add(package)
    require(seen | {CA_PACKAGE} == set(versions), "Unmatched SDK source packages")
    with ThreadPoolExecutor(max_workers=4) as pool:
        files = dict(pool.map(download, index["archives"]))
    files["library-sources.json"] = INDEX
    print(f"Verified source archives and recipes for {len(versions)} SDK packages", flush=True)
    return files
