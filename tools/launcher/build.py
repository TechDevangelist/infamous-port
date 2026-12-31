"""Compiles launcher.c into the two programs to double-click at the top of the Linux zip: "Install inFAMOUS" and "Play inFAMOUS". On Windows or Linux,
with any clang that has ld.lld: the one of tools/port_paths.py.

    python -P tools/launcher/build.py --out <folder>

tools/make_release_zip.py calls programs(); in the zip both need the mark of a program (0o100755).
"""
import argparse
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import port_paths   # noqa: E402

NAMES = {"Install inFAMOUS": [], "Play inFAMOUS": ["-DPLAY"]}
AMD64_FLAGS = ("--no-default-config --target=x86_64-linux-gnu -Os -static -nostdlib -ffreestanding -fno-pic -fno-stack-protector -fcf-protection=none "
               "-fno-asynchronous-unwind-tables -fno-ident -Wall -Wextra -Werror -fuse-ld=lld -Wl,--build-id=none,-z,noexecstack,-s").split()
ARM64_FLAGS = ("--no-default-config --target=aarch64-linux-gnu -Os -static -nostdlib -ffreestanding -fno-pic -fno-stack-protector "
               "-fno-asynchronous-unwind-tables -fno-ident -Wall -Wextra -Werror -fuse-ld=lld -Wl,--build-id=none,-z,noexecstack,-s").split()


def check(b):
    """A fixed-address Linux executable (ET_EXEC) that needs no loader or library, or ValueError"""
    kind, machine = struct.unpack_from("<2H", b, 16)
    at, size, count = struct.unpack_from("<Q", b, 32)[0], *struct.unpack_from("<2H", b, 54)
    parts = {struct.unpack_from("<I", b, at + i * size)[0] for i in range(count)}
    if b[:5] != b"\x7fELF\x02" or kind != 2 or machine not in (62, 183) or parts & {2, 3}:  # PT_DYNAMIC, PT_INTERP
        raise ValueError("the launcher is not a program that runs everywhere")


def programs():
    """{name: its bytes}"""
    llvm, out = port_paths.get("llvm"), {}
    clang = next(p for n in ("clang", "clang.exe") if os.path.isfile(p := os.path.join(llvm, "bin", n)))
    arch = os.environ.get("ARCH") or ("arm64" if os.uname().machine in ("aarch64", "arm64") else "amd64")
    flags = ARM64_FLAGS if arch == "arm64" else AMD64_FLAGS
    with tempfile.TemporaryDirectory() as d:
        for name, more in NAMES.items():
            to = os.path.join(d, "program")
            subprocess.run([clang, *flags, *more, "-o", to, os.path.join(HERE, "launcher.c")], check=True)
            with open(to, "rb") as f:
                out[name] = f.read()
            check(out[name])
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for n, b in programs().items():
        p = os.path.join(a.out, n)
        with open(p, "wb") as f:
            f.write(b)
        os.chmod(p, 0o755)
        print(f"{p}: {len(b)} bytes")
