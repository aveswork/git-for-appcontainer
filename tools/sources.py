"""Fetch immutable inputs and try a patch series without changing a checkout."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".work"
RECIPES = ROOT / "recipes"
PROJECTS = {"git": "git", "msys2": "msys2-runtime"}
GIT_ORG = "https://github.com/git-for-windows/"
RELEASE_API = "https://api.github.com/repos/"
GIT_TAG = r"v[0-9]+\.[0-9]+\.[0-9]+\.windows\.[0-9]+"
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+"


def digest(file):
    result = hashlib.sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked(value, pattern, name):
    require(isinstance(value, str) and re.fullmatch(pattern, value), f"Invalid {name}")
    return value


def write_json(file, value):
    file.write_bytes((json.dumps(value, indent=2) + "\n").encode())


def git(repo, *args, env=None, silent=False, timeout=900):
    return subprocess.run(
        ["git", "-c", "credential.helper=", "-c", "core.autocrlf=false",
         "-c", "core.eol=lf", "-C", str(repo), *map(str, args)],
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})}, check=True,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL if silent else None,
        timeout=timeout,
    ).stdout.decode("utf-8").strip()


def request(url, limit):
    """Only public data is needed, including when the build runs outside CI."""
    req = urllib.request.Request(url, headers={"User-Agent": "git-for-appcontainer"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                require(response.url.startswith("https://"), "Insecure download redirect")
                data = response.read(limit + 1)
                require(0 < len(data) <= limit, "Unexpected download size")
                return data
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def fetch_archive(url, expected, file):
    checked(expected, "[0-9a-f]{64}", "download checksum")
    if not file.exists():
        data = request(url, 16 * 1024 * 1024)
        require(hashlib.sha256(data).hexdigest() == expected, f"Bad digest for {file.name}")
        with file.open("xb") as output:
            output.write(data)
    require(digest(file) == expected, f"Corrupt local archive: {file}")
    return file


def load_lock(path):
    lock = json.loads(path.read_bytes())
    require(lock.get("schema") == 1, "Unsupported source lock")
    checked(lock["sdk"], "[0-9a-f]{40}", "SDK commit")
    checked(lock["git"]["tag"], GIT_TAG, "Git version")
    checked(lock["curl"]["version"], VERSION, "curl version")
    checked(lock["curl"]["sha256"], "[0-9a-f]{64}", "curl digest")
    for name in PROJECTS:
        item = lock[name]
        checked(item["commit"], "[0-9a-f]{40}", f"{name} commit")
        checked(item["archive"], "[0-9a-f]{64}", f"{name} archive")
        patches = item["patches"]
        require(patches and len({p["path"] for p in patches}) == len(patches),
                f"{name} needs a nonempty, ordered set of patches")
        for patch in patches:
            rel = checked(patch["path"], r"(patches|current)/[0-9]{4}-[a-z0-9-]+\.patch", "patch")
            file = RECIPES / name / rel
            require(file.resolve() == file and digest(file) == patch["sha256"], f"Bad patch: {rel}")
    return lock


def newest(lock):
    """Resolve the stable Git/curl releases and MSYS2 runtime main once, before any build."""
    def release(project):
        data = json.loads(request(RELEASE_API + project + "/releases/latest", 2 ** 21))
        require(not data["draft"] and not data["prerelease"], "Expected a stable release")
        return data

    tag = checked(release("git-for-windows/git")["tag_name"], GIT_TAG, "Git release")
    ref = f"refs/tags/{tag}"
    refs = git(ROOT, "ls-remote", "--exit-code", GIT_ORG + "git.git", ref, ref + "^{}")
    tags = {name: commit for commit, name in (line.split() for line in refs.splitlines())}
    git_sha = tags.get(ref + "^{}", tags.get(ref))
    main = git(ROOT, "ls-remote", "--exit-code", GIT_ORG + "msys2-runtime.git", "refs/heads/main")
    for name, sha in (("git", git_sha), ("msys2", main.split()[0])):
        checked(sha, "[0-9a-f]{40}", f"{name} commit")
        if sha != lock[name]["commit"]:
            lock[name].update(commit=sha, archive=None)
    lock["git"]["tag"] = tag

    curl = release("curl/curl")
    version = checked(curl["tag_name"].removeprefix("curl-").replace("_", "."), VERSION,
                      "curl release")
    assets = [a for a in curl["assets"] if a["name"] == f"curl-{version}.tar.xz"]
    require(len(assets) == 1, "Missing or ambiguous curl release archive")
    sha = checked(assets[0].get("digest"), "sha256:[0-9a-f]{64}", "curl release checksum")
    lock["curl"] = {"version": version, "sha256": sha.split(":")[1]}
    return lock


def prepare_source(name, item, downloads):
    """Use a temporary Git index so preflight also works on case-insensitive hosts."""
    project = PROJECTS[name]
    repo = WORK / "repos" / project
    repo.mkdir(parents=True, exist_ok=True)
    if not (repo / "HEAD").is_file():
        git(repo, "init", "--quiet", "--bare")
    require(git(repo, "rev-parse", "--is-bare-repository") == "true", "Expected a bare cache")
    sha = item["commit"]
    try:
        git(repo, "cat-file", "-e", sha + "^{commit}", silent=True)
    except subprocess.CalledProcessError:
        git(repo, "fetch", "--quiet", "--no-tags", "--depth=1", GIT_ORG + project + ".git",
            f"{sha}:refs/heads/src-{sha}")
    require(git(repo, "rev-parse", sha + "^{commit}") == sha, "Unexpected commit")

    archive = downloads / f"{project}-{sha}.tar.gz"
    if not archive.is_file() or item["archive"] is None:
        with tempfile.TemporaryDirectory(dir=downloads) as staging:
            candidate = Path(staging) / "source.tar.gz"
            git(repo, "archive", "--format=tar.gz", f"--output={candidate}", sha)
            if item["archive"] is None:
                item["archive"] = digest(candidate)
            require(digest(candidate) == item["archive"], f"Unexpected {project} archive digest")
            candidate.replace(archive)
    require(digest(archive) == item["archive"], f"Corrupt source archive: {archive}")

    with tempfile.TemporaryDirectory(dir=WORK) as temp:
        env = {"GIT_INDEX_FILE": str(Path(temp) / "index")}
        git(repo, "read-tree", sha, env=env)
        for entry in item["patches"]:
            patch = RECIPES / name / entry["path"]
            print(f"Checking {name} {sha[:12]} + {patch.name}", flush=True)
            git(repo, "apply", "--cached", "--check", "--whitespace=nowarn", patch, env=env)
            git(repo, "apply", "--cached", "--whitespace=nowarn", patch, env=env)
        diff = git(repo, "diff", "--cached", "--name-only", sha, env=env).splitlines()
        expected = ("compat/mingw.c", "setup.c") if name == "git" else (
            "winsup/cygwin/fhandler/pipe.cc", "winsup/cygwin/mm/shared.cc")
        require(set(expected) <= set(diff), f"Patch did not affect expected {name} files")
    return archive


def prepare_inputs(lock):
    downloads = WORK / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    sources = {name: prepare_source(name, lock[name], downloads) for name in PROJECTS}
    v = lock["curl"]["version"]
    archive = f"curl-{v}.tar.xz"
    url = f"https://github.com/curl/curl/releases/download/curl-{v.replace('.', '_')}/{archive}"
    sources["curl"] = fetch_archive(url, lock["curl"]["sha256"], downloads / archive)
    print(f"Verified Git {lock['git']['tag']}, MSYS2 {lock['msys2']['commit'][:12]}, curl {v}")
    return sources
