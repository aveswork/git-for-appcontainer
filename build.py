"""One-command Git for Windows and MSYS2 build for Windows AppContainer."""

import argparse
from pathlib import Path
import shutil
import sys
import tempfile

from tools.distribution import assemble, check_build_paths, package
from tools.release import prepare_transport
from tools.sources import ROOT, WORK, load_lock, newest, prepare_inputs, write_json
from tools.verify import check_runtime
from tools.windows import compile_component, prepare_sdk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    track = parser.add_mutually_exclusive_group()
    track.add_argument("--next", action="store_true", help="use the pinned upgrade candidate")
    track.add_argument("--latest", action="store_true", help="check current upstreams with the candidate patches")
    parser.add_argument("--check", action="store_true", help="verify archives and patch application only")
    parser.add_argument("--sdk", type=Path, help="use an existing trusted, fully provisioned Git SDK")
    args = parser.parse_args()
    if not args.check and sys.platform != "win32":
        parser.error("Building needs Windows x64. Use --check to only verify the source inputs.")
    name = "sources.next.json" if args.latest or args.next else "sources.lock.json"
    lock = load_lock(ROOT / name)
    if args.latest:
        lock = newest(lock)
    sources = prepare_inputs(lock)
    if args.check:
        write_json(WORK / "checked-inputs.json", lock)
        print("Source check passed. No binaries were built.")
        return
    sdk = prepare_sdk(lock["sdk"], args.sdk)
    with tempfile.TemporaryDirectory(dir=WORK, prefix="build-") as temp:
        root = Path(temp)
        parts = {}
        for component in ("msys2", "git", "curl"):
            parts[component] = compile_component(
                component, lock, sources[component], sdk, root / component)
        prepare_transport(parts["curl"], sdk)
        runtime = root / "runtime"
        assemble(parts, runtime)
        check_build_paths(runtime, [sdk, WORK])
        check_runtime(runtime, sdk, lock)
        output = root / "output"
        package(runtime, lock, sources, output)
        dest = ROOT / "dist"
        dest.mkdir(exist_ok=True)
        # Each run gets its own directory so a failed candidate cannot replace a good build.
        target = dest / root.name
        shutil.move(output, target)
        print(f"Built and tested {target}", flush=True)


if __name__ == "__main__":
    main()
