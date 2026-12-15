"""Assemble the runtime overlay, preserve source material and verify the archives."""

import hashlib
from pathlib import Path
import shutil
import zipfile

from .libraries import library_sources
from .sources import ROOT, digest, require, write_json
from .windows import git_version

NOTICES = ("LICENSE", "THIRD_PARTY.md", "LICENSES/git-COPYING", "LICENSES/curl-COPYING",
           "LICENSES/msys2-COPYING", "LICENSES/msys2-COPYING.LIB", "LICENSES/msys2-CYGWIN_LICENSE")
BUILD_FILES = ("build.py", "README.md", "recipes/build-packages.txt", "recipes/build.sh",
               "recipes/git/build.sh", "recipes/curl/build.sh", "recipes/msys2/build.sh",
               "tools/release.py", "tools/libraries.py", "recipes/library-sources.json",
               "tools/distribution.py", "tools/sources.py", "tools/verify.py", "tools/windows.py",
               "tests/appcontainer.c", "tests/msys-pipe.c", "tests/test_sources.py")
CURL_FILES = ("curl.exe", "libcurl-4.dll", "libcurl-openssl-4.dll",
              "openssl.exe", "ca-bundle.crt", "CURL-LICENSE.txt")


def assemble(parts, root):
    git = root / "mingw64"
    shutil.copytree(parts["git"] / "mingw64", git)
    notices = git / "share/licenses/git-for-appcontainer"
    for name in NOTICES:
        target = notices / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    dll = root / "usr/bin/msys-2.0.dll"
    dll.parent.mkdir(parents=True)
    shutil.copyfile(parts["msys2"] / "usr/bin/msys-2.0.dll", dll)
    require({f.name for f in parts["curl"].iterdir()} == set(CURL_FILES), "Unexpected curl files")
    for name in CURL_FILES:
        source = parts["curl"] / name
        if name == "CURL-LICENSE.txt":
            target = git / "share/licenses/aves-curl" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            continue
        # curl looks for this filename next to its executable on Windows.
        target_name = "curl-ca-bundle.crt" if name == "ca-bundle.crt" else name
        shutil.copyfile(source, git / "bin" / target_name)
        if name.endswith(".dll"):
            shutil.copyfile(source, git / "libexec/git-core" / name)
    for name in ("bin/git.exe", "bin/gitk", "libexec/git-core/git-remote-https.exe",
                 "libexec/git-core/git-send-email", "share/licenses/aves-git/COPYING"):
        require((git / name).stat().st_size > 0, f"Missing Git component: {name}")
    require(digest(git / "bin/libcurl-4.dll") == digest(git / "bin/libcurl-openssl-4.dll"),
            "The two Git helper locations need matching OpenSSL libraries")


def check_build_paths(runtime, directories):
    """Reject paths to the build tree in shipped files, including C/C++ diagnostics."""
    needles = set()
    for directory in directories:
        path = str(directory).replace("\\", "/").rstrip("/")
        require(len(path) > 3 and path[1:3] == ":/", "Expected an absolute Windows build path")
        msys = "/" + path[0].lower() + path[2:]
        for variant in (path, msys):
            for encoding in ("utf-8", "utf-16le"):
                needles.add((variant + "/").encode(encoding).lower())
    for name, file in tree(runtime).items():
        data = file.read_bytes().lower().replace(b"\\", b"/")
        require(not any(needle in data for needle in needles),
                f"Build directory embedded in {name}")


def tree(root):
    result = {}
    for file in sorted(root.rglob("*")):
        require(not file.is_symlink() and file.resolve() == file, "Redirected distribution input")
        if file.is_file():
            result[file.relative_to(root).as_posix()] = file
    require(result and len({n.casefold() for n in result}) == len(result), "Empty or ambiguous tree")
    return result


def make_zip(output, files):
    require(not output.exists(), f"Destination already exists: {output}")
    with zipfile.ZipFile(output, "x") as archive:
        for name, file in sorted(files.items()):
            # Ignore extraction timestamps and host permission bits. Repacking the
            # same inputs with the same compressor should retain the archive digest.
            require(file.is_file() and file.resolve() == file, f"Unexpected input: {name}")
            item = zipfile.ZipInfo(name)
            item.compress_type = zipfile.ZIP_DEFLATED
            item.create_system = 0
            item.external_attr = 0x20
            item.file_size = file.stat().st_size
            with file.open("rb") as data, archive.open(item, "w") as member:
                shutil.copyfileobj(data, member, length=1024 * 1024)
    with zipfile.ZipFile(output) as archive:
        require(archive.namelist() == sorted(files), "Archive members differ")
        for name, file in files.items():
            with archive.open(name) as member:
                h = hashlib.sha256()
                for block in iter(lambda: member.read(1024 * 1024), b""):
                    h.update(block)
            require(h.hexdigest() == digest(file), f"Zip round trip failed for {name}")


def package(runtime, lock, sources, output):
    """Write only allowlisted inputs. Never package an SDK, a checkout or a test fixture."""
    output.mkdir()
    files = tree(runtime)
    metadata = {
        "schema": 1, "platform": "windows-x64", "gitVersion": git_version(lock),
        "sources": lock, "files": [
            {"path": name, "size": file.stat().st_size, "sha256": digest(file)}
            for name, file in files.items()
        ],
    }
    write_json(output / "manifest.json", metadata)
    write_json(output / "sources.lock.json", lock)
    make_zip(output / "git-appcontainer-windows-x64.zip", files)
    ingredients = {name: ROOT / name for name in BUILD_FILES + NOTICES}
    ingredients["sources.lock.json"] = output / "sources.lock.json"
    for component, archive in sources.items():
        key = "sha256" if component == "curl" else "archive"
        require(digest(archive) == lock[component][key], f"Source changed: {component}")
        ingredients["upstream/" + archive.name] = archive
    for name in ("git", "msys2"):
        for patch in lock[name]["patches"]:
            rel = f"recipes/{name}/" + patch["path"]
            require(digest(ROOT / rel) == patch["sha256"], "Patch changed during build")
            ingredients[rel] = ROOT / rel
    make_zip(output / "sources.zip", ingredients)
    make_zip(output / "library-sources.zip", library_sources(runtime, lock["sdk"]))
    index = "".join(f"{digest(file)}  {file.name}\n" for file in sorted(output.iterdir()))
    (output / "SHA256SUMS").write_bytes(index.encode())
    print(f"Verified {len(files)} files and three archives", flush=True)
