"""A stand-in for libxml2.so.2, which LLVM's linker does not start without.

lld asks libxml2 only when it merges the manifests of Windows programs, never here. Newer systems (SteamOS, Arch, Ubuntu from 25.10 on) have
libxml2.so.16 instead, and a linker that does not start cannot make the library that it misses. So the file is written here byte by byte: a
shared library of a page or two, with the names and versions that lld looks for, whose functions return 0. It goes to tools-cache/llvm/lib,
where lld looks first (its RUNPATH is $ORIGIN/../lib), on every PC, so that what is tested on one is what all others get.
"""
import os
import struct

NAME = "libxml2.so.2"
OLD, NEW = "LIBXML2_2.4.30", "LIBXML2_2.6.0"
FUNCTIONS = [(n, OLD) for n in ("xmlSetGenericErrorFunc", "xmlDocGetRootElement", "xmlNewDoc", "xmlDocSetRootElement", "xmlDocDumpFormatMemoryEnc",
                                "xmlUnlinkNode", "xmlFreeNode", "xmlAddChild", "xmlNewProp", "xmlNewNs", "xmlStrdup", "xmlCopyNamespace", "xmlFreeNs",
                                "xmlFreeDoc")] + [("xmlReadMemory", NEW)]
POINTER = ("xmlFree", OLD)                                     # a variable that holds a function's address
AMD64_CODE = b"\xf3\x0f\x1e\xfa\x31\xc0\xc3"                 # endbr64; xor eax, eax; ret
ARM64_CODE = b"\xd2\x80\x00\x00\xd6\x5f\x03\xc0"             # mov x0, #0; ret
CODE = ARM64_CODE if os.uname().machine in ("aarch64", "arm64") else AMD64_CODE
PAGE = 0x1000


def elf_hash(name):
    h = 0
    for c in name.encode():
        h = (h << 4) + c
        g = h & 0xF0000000
        h = (h ^ (g >> 24)) & ~g & 0xFFFFFFFF
    return h


def library():
    """-> the bytes of the file: a page to read and run (tables, code), a page to write (the pointer, the loader's table)"""
    strings, at = bytearray(b"\0"), {}

    def text(s):
        if s not in at:
            at[s] = len(strings)
            strings.extend(s.encode() + b"\0")
        return at[s]
    text(NAME)
    symbols = FUNCTIONS + [POINTER]
    for n, v in symbols:
        text(n), text(v)
    many = len(symbols) + 1
    out, place = bytearray(64 + 4 * 56), {}

    def put(what, data, align=8):
        out.extend(b"\0" * (-len(out) % align))
        place[what] = len(out)
        out.extend(data)
    # one bucket: the loader walks all names, there are sixteen
    put("hash", struct.pack("<%dI" % (3 + many), 1, many, 1, *[(i + 1) % many for i in range(many)]))
    put("strings", strings)
    put("symbols", b"\0" * 24 * many)
    put("versym", struct.pack("<%dH" % many, 0, *[2 if v == OLD else 3 for _, v in symbols]), 2)
    versions = [(NAME, 1, 1), (OLD, 0, 2), (NEW, 0, 3)]        # name, flags (1: the file itself), number
    put("verdef", b"".join(struct.pack("<HHHHIIIII", 1, flags, number, 1, elf_hash(n), 20, 28 if k + 1 < len(versions) else 0, text(n), 0)
                           for k, (n, flags, number) in enumerate(versions)))
    put("rela", b"\0" * 24)
    put("code", CODE, 16)
    read = len(out)
    out.extend(b"\0" * (-len(out) % PAGE))
    put("pointer", struct.pack("<Q", 0))
    dynamic = [(14, text(NAME)), (4, place["hash"]), (5, place["strings"]), (10, len(strings)), (6, place["symbols"]), (11, 24), (0x6FFFFFF0, place["versym"]),
               (0x6FFFFFFC, place["verdef"]), (0x6FFFFFFD, len(versions)), (7, place["rela"]), (8, 24), (9, 24), (0, 0)]
    put("dynamic", b"".join(struct.pack("<QQ", *d) for d in dynamic), 16)
    table = b"\0" * 24
    for n, _ in symbols:
        own = (0x11, 0, 2, place["pointer"], 8) if n == POINTER[0] else (0x12, 0, 1, place["code"], len(CODE))
        table += struct.pack("<IBBHQQ", at[n], *own)
    out[place["symbols"]:place["symbols"] + len(table)] = table
    machine = os.uname().machine
    arm64 = machine in ("aarch64", "arm64")
    out[place["rela"]:place["rela"] + 24] = (
        struct.pack("<QQQ", place["pointer"], (1027 << 32) | 0, place["code"])
        if arm64 else
        struct.pack("<QQQ", place["pointer"], 8, place["code"])  # R_X86_64_RELATIVE
    )
    write, size = place["pointer"], len(out)
    parts = [(1, 5, 0, read, PAGE), (1, 6, write, size - write, PAGE), (2, 6, place["dynamic"], 16 * len(dynamic), 8), (0x6474E551, 6, 0, 0, 16)]
    head = b"\x7fELF\2\1\1" + b"\0" * 9 + struct.pack(
        "<HHIQQQIHHHHHH",
        3, 183 if arm64 else 62, 1, 0, 64, 0, 0, 64, 56, len(parts), 0, 0, 0,
    )
    for kind, may, where, long, align in parts:
        head += struct.pack("<IIQQQQQQ", kind, may, where, where, where, long, long, align)
    out[:len(head)] = head
    return bytes(out)


def put_beside(llvm):
    """Into the lib folder of our own LLVM"""
    to = os.path.join(llvm, "lib", NAME)
    os.makedirs(os.path.dirname(to), exist_ok=True)
    with open(to + ".new", "wb") as f:
        f.write(library())
    os.chmod(to + ".new", 0o755)
    os.replace(to + ".new", to)
