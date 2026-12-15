"""Offline tests against staged binaries. No machine-wide Git settings are changed."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .sources import ROOT, require
from .windows import bash, git_version, msys_path


def check_runtime(root, sdk, lock):
    # A hosted checkout may inherit access through a group unavailable to the
    # container. The runner's local temp folder is on its profile drive.
    # Only the disposable fixture receives new read and execute permissions.
    temp_root = Path(os.environ["LOCALAPPDATA"]) / "Temp"
    with tempfile.TemporaryDirectory(prefix="git-smoke-", dir=temp_root) as temp:
        fixture = Path(temp)
        repo = fixture / "repo"
        repo.mkdir()
        config = fixture / "empty.gitconfig"
        config.touch()
        bin_dir = root / "mingw64/bin"
        system = Path(os.environ["SYSTEMROOT"])
        env = {
            "SYSTEMROOT": str(system), "WINDIR": str(system), "TEMP": temp, "TMP": temp,
            "HOME": temp, "USERPROFILE": temp, "PATH": os.pathsep.join(
                str(p) for p in (bin_dir, system / "System32", system)),
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(config),
            "LC_ALL": "C", "LANG": "C",
            "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "file",
        }

        def run(*args, cwd=repo, timeout=90):
            return subprocess.run(
                args, cwd=cwd, env=env, timeout=timeout, check=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            ).stdout.decode("utf-8").strip()

        def git(*args):
            return run(bin_dir / "git.exe", *args)

        require(git("--version") == "git version " + git_version(lock), "Unexpected Git version")
        curl = run(bin_dir / "curl.exe", "--version")
        version = lock["curl"]["version"]
        require(curl.startswith(f"curl {version} ") and f"libcurl/{version} " in curl
                and "OpenSSL/" in curl and "Debug" not in curl, "Unexpected curl backend")
        # The release is an overlay, so borrow the SDK's shell only for this disposable fixture.
        test_bin = fixture / "runtime/mingw64/bin"
        shell_bin = fixture / "runtime/usr/bin"
        (fixture / "runtime/tmp").mkdir(parents=True)
        for source, destination, program in (
            (bin_dir, test_bin, "git.exe"), (sdk / "usr/bin", shell_bin, "bash.exe")
        ):
            destination.mkdir(parents=True)
            shutil.copyfile(source / program, destination / program)
            for file in source.glob("*.dll"):
                if file.name.lower() != "msys-2.0.dll":
                    shutil.copyfile(file, destination / file.name)
        shutil.copyfile(root / "usr/bin/msys-2.0.dll", shell_bin / "msys-2.0.dll")
        # Local transport calls sh to run git-upload-pack. Supply only the
        # matching shell and its DLLs, never another copy of Git from the SDK.
        shutil.copyfile(sdk / "usr/bin/sh.exe", shell_bin / "sh.exe")
        env["PATH"] = os.pathsep.join((str(bin_dir), str(shell_bin), str(system / "System32")))
        git("init", "-q", "-b", "main")
        sample = repo / "nested folder" / "file.txt"
        sample.parent.mkdir()
        sample.write_bytes(b"local git test\n")
        git("add", "--", "nested folder/file.txt")
        git("-c", "user.name=Smoke", "-c", "user.email=smoke@example.invalid",
            "commit", "-q", "-m", "Fixture")
        git("fsck", "--strict")
        require(git("show", "HEAD:nested folder/file.txt") == "local git test", "Bad blob")
        git("clone", "-q", "--no-local", str(repo), str(fixture / "clone"))
        require((fixture / "clone/nested folder/file.txt").read_bytes() == sample.read_bytes(),
                "Cloned content differs")
        print("Passed Git version, commit, fsck, clone and curl/OpenSSL tests", flush=True)

        env["PATH"] = os.pathsep.join(str(p) for p in (test_bin, shell_bin, system / "System32"))
        env["GIT_OPTIONAL_LOCKS"] = "0"
        require(run(shell_bin / "bash.exe", "--noprofile", "--norc", "-ec",
                    "printf 'ok\\n' | { read -r line; printf '%s' \"$line\"; }") == "ok",
                "MSYS2 pipeline failed")
        print("Passed MSYS2 pipeline test", flush=True)
        # Check fork and pipe directly as well as through the shell. The test
        # client validates the bytes it reads and its child's exit status.
        msys = shell_bin / "msys-pipe.exe"
        bash(sdk, ["-c", 'exec /usr/bin/gcc "$@"', "gcc", "-O2", "-Wall", "-Wextra",
                   "-Wl,--dynamicbase,--high-entropy-va",
                   msys_path(ROOT / "tests/msys-pipe.c"), "-o", msys_path(msys)])
        run(msys)
        probe = fixture / "smoke.exe"
        subprocess.run(
            [sdk / "ucrt64/bin/gcc.exe", "-std=c11", "-O2", "-Wall", "-Wextra", "-municode",
             ROOT / "tests/appcontainer.c", "-o", probe, "-luserenv", "-ladvapi32"],
            check=True, timeout=180, cwd=fixture,
            env={**os.environ, "PATH": str(sdk / "ucrt64/bin") + os.pathsep + os.environ["PATH"]},
        )
        # CreateProcess resolves the AppContainer profile via the current user's
        # known folders. Keep those paths, without passing arbitrary CI variables.
        for key in ("USERPROFILE", "APPDATA", "LOCALAPPDATA", "SYSTEMDRIVE",
                    "PROGRAMDATA", "PROGRAMFILES", "PUBLIC", "COMSPEC"):
            if key in os.environ:
                env[key] = os.environ[key]
        # The probe owns five 30 s child deadlines and cleans up the profile itself.
        run(probe, cwd=fixture, timeout=210)
        print("Passed AppContainer Git, MSYS2, Bash and shell-to-Git tests without network capabilities",
              flush=True)
