"""Prepare a private SDK, then build the three components in disjoint directories."""

import os
from pathlib import Path
import re
import subprocess

from .sources import GIT_ORG, RECIPES, WORK, checked, digest, git, require


def msys_path(path):
    posix = Path(path).resolve().as_posix()
    require(re.fullmatch(r"[A-Za-z]:/[^\r\n]+", posix), "Expected a local Windows path")
    return "/" + posix[0].lower() + posix[2:]


def bash(sdk, args, *, capture=False):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(
        ("GIT_", "BASH_", "GITHUB_", "RUNNER_", "MSYS", "MAKEFLAGS", "SHELLOPTS", "CDPATH"))}
    env["PATH"] = os.pathsep.join(str(p) for p in (
        sdk / "usr/bin", sdk / "ucrt64/bin", Path(os.environ["SYSTEMROOT"]) / "System32"))
    result = subprocess.run(
        [sdk / "usr/bin/bash.exe", "--noprofile", "--norc", *args],
        # Detached Windows sessions can supply an invalid stdin to configure.
        cwd=sdk, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE if capture else None,
        check=True, timeout=3 * 60 * 60,
    )
    return result.stdout.decode("utf8").strip() if capture else None


def inventory(text):
    packages = {}
    for line in text.splitlines():
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+_.-]* [A-Za-z0-9+_.:~-]+", line),
                "Invalid SDK package inventory")
        name, version = line.split()
        require(name not in packages, f"Duplicate SDK package: {name}")
        packages[name] = version
    require(packages, "Empty SDK inventory")
    return packages


def check_plan(plan, expected, missing):
    pending = set(missing)
    for line in plan.splitlines():
        name, version, sha, url = line.split("|")
        require(name in pending and expected[name] == version, "Unpinned SDK package")
        checked(sha, "[a-f0-9]{64}", "package digest")
        require(url in {
            f"https://{host}/msys/x86_64/{name}-{version}-x86_64.pkg.tar.zst"
            for host in ("mirror.msys2.org", "repo.msys2.org")
        }, "Unexpected package source")
        pending.remove(name)
    require(not pending, "Incomplete SDK package plan")


def check_install_paths(sdk):
    """Never provision into an SDK containing a redirected installation target."""
    require(sdk.resolve() == sdk, "Redirected SDK")
    identities = {}
    pending = [sdk]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                require(not (info.st_file_attributes & 0x400), "Reparse point in SDK")
                if entry.is_dir(follow_symlinks=False):
                    pending.append(entry.path)
                else:
                    # Windows DirEntry.stat may not supply link counts or file IDs.
                    info = os.stat(entry.path, follow_symlinks=False)
                    if info.st_nlink > 1:
                        identity = (info.st_dev, info.st_ino, info.st_nlink)
                        identities[identity] = identities.get(identity, 0) + 1
    require(all(key[2] == count for key, count in identities.items()), "Link outside SDK")


def prepare_sdk(commit, supplied=None):
    require(os.name == "nt", "Use a Windows x64 machine to compile, or pass --check")
    sdk = Path(supplied).resolve() if supplied else WORK / "git-sdk-64"
    if not sdk.exists():
        require(not supplied, "Supplied SDK does not exist")
        sdk.mkdir(parents=True)
        git(sdk, "init", "--quiet")
        git(sdk, "fetch", "--depth=1", "--no-tags", GIT_ORG + "git-sdk-64.git",
            commit, timeout=1800)
        git(sdk, "checkout", "--quiet", "--detach", commit, timeout=1200)
    require(git(sdk, "rev-parse", "HEAD") == commit, "Unexpected Git SDK revision")
    if not supplied:
        check_install_paths(sdk)
    expected = inventory((RECIPES / "build-packages.txt").read_text(encoding="utf8"))

    def pacman(*args, capture=True):
        return bash(sdk, ["-c", 'export PATH=/usr/bin:/opt/bin:/ucrt64/bin; exec pacman "$@"',
                          "sdk", *args], capture=capture)

    installed = inventory(pacman("-Q"))
    require(installed.items() <= expected.items(), "SDK package versions differ")
    missing = [name for name in expected if name not in installed]
    if missing:
        require(not supplied, "Supplied SDK must already contain the pinned packages")
        for name in ("var/lib/pacman/sync/msys.db", "var/lib/pacman/sync/msys.db.sig",
                     "etc/pacman.conf", "etc/pacman.d/mirrorlist.msys"):
            actual = git(sdk, "hash-object", "--no-filters", name)
            require(actual == git(sdk, "rev-parse", commit + ":" + name), "Changed SDK metadata")
        policy = bash(sdk, ["-c", "exec /usr/bin/pacman-conf SigLevel"], capture=True)
        require(policy.splitlines() == ["PackageRequired", "PackageTrustedOnly",
                                        "DatabaseRequired", "DatabaseTrustedOnly"],
                "SDK must require trusted package and database signatures")
        plan = pacman("-Sp", "--print-format", "%n|%v|%h|%l", "--", *missing)
        check_plan(plan, expected, missing)
        pacman("-S", "--needed", "--noconfirm", "--", *missing, capture=False)
        require(inventory(pacman("-Q")) == expected, "Incomplete SDK provisioning")
    print(f"Verified Git SDK {commit[:12]} and {len(expected)} packages", flush=True)
    return sdk


def git_version(lock):
    return lock["git"]["tag"][1:] + ".aves.2"


def compile_component(name, lock, archive, sdk, output):
    """Run one recipe with a verified source archive and the ordered patch list."""
    item = lock[name]
    expected = item["sha256" if name == "curl" else "archive"]
    require(digest(archive) == expected, "Source archive changed")
    revision = {"git": git_version(lock), "msys2": lock["msys2"]["commit"],
                "curl": lock["curl"]["version"]}[name]
    patches = []
    for entry in item.get("patches", []):
        patch = RECIPES / name / entry["path"]
        require(digest(patch) == entry["sha256"], "Patch changed")
        patches.append(msys_path(patch))
    print(f"Building {name} {revision}", flush=True)
    bash(sdk, [msys_path(RECIPES / "build.sh"), name, msys_path(archive),
               msys_path(output), revision, *patches])
    return output / "install"
