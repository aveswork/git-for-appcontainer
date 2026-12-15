"""Use the SDK's GNU strip on private copies of unsigned release images."""

import os
from pathlib import Path
import struct
import subprocess

from .sources import require


def headers(data):
    pe = struct.unpack_from("<I", data, 60)[0]
    require(data[:2] == b"MZ" and data[pe:pe+6] == b"PE\0\0d\x86", "Not an x64 image")
    opt = pe + 24
    count = struct.unpack_from("<H", data, pe + 6)[0]
    size = struct.unpack_from("<H", data, pe + 20)[0]
    require(size >= 168 and opt + size + 40 * count <= len(data)
            and data[opt:opt+2] == b"\x0b\x02"
            and struct.unpack_from("<I", data, opt + 108)[0] >= 7, "Invalid PE header")
    require(not any(data[opt+144:opt+152]), "Refusing to modify a signed image")
    sections = {}
    for start in range(opt + size, opt + size + 40 * count, 40):
        name, length, rva, raw_size, offset = struct.unpack_from("<8sIIII", data, start)
        sections[name.rstrip(b"\0")] = (rva, length, offset, raw_size)
    return opt, sections


def strip_image(path, sdk):
    original = path.read_bytes()
    before, sections = headers(original)
    debug = struct.unpack_from("<II", original, before + 160)
    # cv2pdb in the Git SDK puts a CodeView record in a final .debug section.
    # GNU strip removes the section but can leave a dangling directory entry.
    if debug != (0, 0):
        require(b".debug" in sections, f"Unexpected debug section in {path.name}")
        rva, length, offset, raw_size = sections[b".debug"]
        delta = debug[0] - rva
        require(debug[1] == 28 and 0 <= delta <= min(length, raw_size) - 28
                and struct.unpack_from("<I", original, offset + delta + 12)[0] == 2,
                "Unexpected CodeView format")
    env = {**os.environ, "PATH": str(sdk / "ucrt64/bin") + os.pathsep +
           str(Path(os.environ["SYSTEMROOT"]) / "System32")}
    subprocess.run([sdk / "ucrt64/bin/strip.exe", "--strip-all", path],
                   env=env, cwd=path.parent, check=True, timeout=90)
    data = bytearray(path.read_bytes())
    after, result = headers(data)
    require(not any(data[after-12:after-4]) and b".debug" not in result
            and original[before+70:before+72] == data[after+70:after+72],
            "Unexpected release image metadata")
    for name in (b".text", b".pdata", b".xdata", b".reloc"):
        if name not in sections:
            continue
        rva, length, start, _ = sections[name]
        target, size, out, _ = result[name]
        require((target, size) == (rva, length)
                and data[out:out+size] == original[start:start+length],
                f"Release conversion modified {name!r} in {path.name}")
    remaining = struct.unpack_from("<II", data, after + 160)
    if remaining != (0, 0):
        require(remaining == debug and not any(
            r <= remaining[0] < r + n for r, n, _, _ in result.values()),
            "Unexpected remaining debug directory")
        struct.pack_into("<II", data, after + 160, 0, 0)
        struct.pack_into("<I", data, after + 64, 0)
        path.write_bytes(data)


def prepare_transport(folder, sdk):
    # These files alone are produced by the curl recipe. The Git SDK and the
    # independent MSYS2 runtime must remain untouched.
    for name in ("curl.exe", "libcurl-4.dll", "openssl.exe"):
        strip_image(folder / name, sdk)
    (folder / "libcurl-openssl-4.dll").write_bytes((folder / "libcurl-4.dll").read_bytes())
