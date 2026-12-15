"""Network-free regression tests for dependency and archive checks."""

import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools.distribution import assemble, check_build_paths, make_zip, tree
from tools.libraries import validate_index
from tools.sources import ROOT, digest, fetch_archive, load_lock, newest, write_json
from tools.windows import check_plan, inventory


class SourceChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name).resolve()

    def test_pinned_patch_names_and_digests(self):
        lock = load_lock(ROOT / "sources.lock.json")
        if (ROOT / "sources.next.json").exists():
            load_lock(ROOT / "sources.next.json")
        for invalid in ({"path": "../external.patch"}, {"sha256": "0" * 64}):
            edited = copy.deepcopy(lock)
            edited["git"]["patches"][0].update(invalid)
            file = self.temp / "pins.json"
            write_json(file, edited)
            with self.assertRaises(ValueError):
                load_lock(file)

    def test_sdk_source_index_cannot_drop_a_library_or_signature(self):
        sdk = load_lock(ROOT / "sources.next.json")["sdk"]
        index = validate_index(sdk)
        with self.assertRaises(ValueError):
            validate_index("a" * 40)
        for suffix in (".src.tar.zst.sig", "/PKGBUILD"):
            incomplete = copy.deepcopy(index)
            incomplete["archives"] = [item for item in index["archives"]
                                      if not item["path"].endswith(suffix)]
            file = self.temp / "index.json"
            write_json(file, incomplete)
            with patch("tools.libraries.INDEX", file), self.assertRaises(ValueError):
                validate_index(sdk)

    def test_rejects_corruption_even_on_a_cache_hit(self):
        path = self.temp / "curl.tar.xz"
        data = b"archive"
        expected = hashlib.sha256(data).hexdigest()
        path.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "Corrupt"):
            fetch_archive("https://example.invalid", expected, path)

    def test_resolve_tag_to_commit_and_reject_ambiguous_downloads(self):
        original = load_lock(ROOT / "sources.lock.json")
        tag = "v2.99.0.windows.1"
        ref = "refs/tags/" + tag
        git_release = {"tag_name": tag, "draft": False, "prerelease": False}
        asset = {"name": "curl-8.99.0.tar.xz", "digest": "sha256:" + "d" * 64}
        curl = dict(git_release, tag_name="curl-8_99_0", assets=[asset])

        def resolve():
            replies = [json.dumps(git_release).encode(), json.dumps(curl).encode()]
            refs = ["a" * 40 + "\t" + ref + "\n" + "b" * 40 + "\t" + ref + "^{}",
                    "c" * 40 + "\trefs/heads/main"]
            with patch("tools.sources.request", side_effect=replies), \
                 patch("tools.sources.git", side_effect=refs):
                return newest(copy.deepcopy(original))

        lock = resolve()
        self.assertEqual(lock["git"]["commit"], "b" * 40)
        self.assertIsNone(lock["git"]["archive"])
        self.assertEqual(lock["msys2"]["commit"], "c" * 40)
        self.assertEqual(lock["curl"]["sha256"], "d" * 64)
        curl["assets"].append(asset)
        with self.assertRaises(ValueError):
            resolve()

    def test_sdk_change_is_not_an_implicit_update(self):
        expected = inventory("example 1.2-3\n")
        url = "https://repo.msys2.org/msys/x86_64/example-1.2-3-x86_64.pkg.tar.zst"
        plan = "example|1.2-3|" + "a" * 64 + "|" + url
        check_plan(plan, expected, ["example"])
        for broken in ("", plan.replace("1.2-3", "1.2-4"), plan + "\n" + plan,
                       plan.replace("repo.msys2.org", "other.invalid")):
            with self.assertRaises(ValueError):
                check_plan(broken, expected, ["example"])

    def test_overlay_includes_curl_in_both_git_locations(self):
        parts = {name: self.temp / name for name in ("git", "msys2", "curl")}
        git = parts["git"] / "mingw64"
        for file in (git / "bin/git.exe", git / "bin/gitk", git / "libexec/git-core/git-send-email",
                     git / "libexec/git-core/git-remote-https.exe", git / "share/licenses/aves-git/COPYING",
                     parts["msys2"] / "usr/bin/msys-2.0.dll"):
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"fixture")
        parts["curl"].mkdir()
        for name in ("curl.exe", "libcurl-4.dll", "libcurl-openssl-4.dll",
                     "openssl.exe", "ca-bundle.crt", "CURL-LICENSE.txt"):
            (parts["curl"] / name).write_bytes(b"curl fixture")
        root = self.temp / "runtime"
        assemble(parts, root)
        self.assertEqual((root / "mingw64/bin/curl-ca-bundle.crt").read_bytes(), b"curl fixture")
        for path in ("bin", "libexec/git-core"):
            for name in ("libcurl-4.dll", "libcurl-openssl-4.dll"):
                self.assertEqual((root / "mingw64" / path / name).read_bytes(), b"curl fixture")
        (parts["curl"] / "extra.dll").touch()
        with self.assertRaisesRegex(ValueError, "Unexpected curl files"):
            assemble(parts, self.temp / "bad")

    def test_rejects_binaries_tied_to_a_build_machine(self):
        file = self.temp / "image.dll"
        paths = [r"C:\Work\Example", r"D:\example-sdk"]
        for entry in (b"C:/WORK/Example/src/file.c", b"/c/work/example/a.c",
                      "d:\\example-sdk\\bin\\sh".encode("utf-16le")):
            file.write_bytes(b"MZ\0\0" + entry + b"\0")
            with self.assertRaisesRegex(ValueError, "embedded in image.dll"):
                check_build_paths(self.temp, paths)
        file.write_bytes(b"/usr/src/msys2-runtime/file.c")
        check_build_paths(self.temp, paths)

    def test_archive_keeps_relative_names_and_bytes(self):
        root = self.temp / "fixture"
        folder = root / "mingw64/bin"
        folder.mkdir(parents=True)
        binary = folder / "git.exe"
        binary.write_bytes(b"not executed")
        output = self.temp / "sample.zip"
        make_zip(output, tree(root))
        os.utime(binary, (1_700_000_000, 1_700_000_000))
        repacked = self.temp / "sample-2.zip"
        make_zip(repacked, tree(root))
        self.assertEqual(digest(output), digest(repacked))
        with zipfile.ZipFile(output) as archive:
            self.assertEqual(archive.namelist(), ["mingw64/bin/git.exe"])
            self.assertEqual(hashlib.sha256(archive.read("mingw64/bin/git.exe")).hexdigest(),
                             digest(binary))
