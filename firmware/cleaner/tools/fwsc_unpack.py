#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 J0KERPACK
"""fwsc_unpack.py PKG.fwsc OUTDIR: the inverse of fm1-base's tools/fm1pkg_make.py for an InfeKt-FM1 package.

Writes OUTDIR/app.bin (the app image, trailing 0xFF of the slot cut), OUTDIR/ota.bin (the update loader),
OUTDIR/flash.bin (the decrypted flash image) and prints the identity, the chip key and the CRC checks.
app.bin is what the build writes as fm1/build/cleaner-mble.bin; it loads at the ELF's flash address (0x2000120 + ...,
see the ELF's first PT_LOAD), so `llvm-objdump -D -b binary` style disassembly or a byte compare against the
rebuilt ELF's sections works on it (tools/fw_match.py).
"""
import struct
import sys
from pathlib import Path

APP_SLOT = 0x8DFBC


def _tab():
    t = []
    for i in range(256):
        c = i << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) if c & 0x8000 else (c << 1)
        t.append(c & 0xFFFF)
    return t


T = _tab()


def crc16(d, c=0):
    for b in d:
        c = ((c << 8) & 0xFFFF) ^ T[((c >> 8) ^ b) & 0xFF]
    return c


def enc(buf, off, size, key=0xFFFF):
    for i in range(size):
        buf[off + i] ^= key & 0xFF
        key = ((key << 1) ^ (0x1021 if key & 0x8000 else 0)) & 0xFFFF


def sfc(buf, off, size, base, key):
    for i in range(0, size, 32):
        enc(buf, off + i, min(size - i, 32), key ^ ((off + i - base) >> 2))


def chipkey_decode(d):
    s = sum(d[:16]) & 0xFF
    s = 0xAA if s >= 0xE0 else 0x55 if s <= 0x10 else s
    return sum(1 << i for i in range(16) if (d[16 + i] ^ d[15 - i]) < s)


def unpack(raw):
    # the identity: one marker byte after each of the first 20 blocks of 0x2F bytes
    ident, logical = "", bytearray()
    for i in range(20):
        logical += raw[i * 0x30:i * 0x30 + 0x2F]
        m = raw[i * 0x30 + 0x2F]
        if m != 0x7D:
            ident += chr((m - i - 1) & 0xFF)
    logical += raw[20 * 0x30:]
    hdr = bytearray(logical[0:0x40]); enc(hdr, 0, 0x40)
    total, nfiles = struct.unpack_from("<IH", hdr, 4)
    files = {}
    for i in range(nfiles):
        e = bytearray(logical[0x40 + i * 0x50:0x40 + (i + 1) * 0x50]); enc(e, 0, 0x50)
        typ, idx, dcrc, _, off, ln, _ = struct.unpack_from("<HHHHIII", e, 0)
        name = e[0x40:].split(b"\0")[0].decode()
        d = bytes(logical[off:off + ln])
        files[name] = (d, crc16(d) == dcrc)
    return ident, files


def flash_app(flash):
    head = bytearray(flash[0:0x4000])
    ents = {}
    for o in range(32, 32 * 8, 32):
        e = bytearray(head[o:o + 32]); enc(e, 0, 32)
        if crc16(e[2:32]) != struct.unpack_from("<H", e, 0)[0]:
            break
        _, off, size, flags, _, _ = struct.unpack_from("<HIIBBH", e, 2)
        ents[e[16:32].split(b"\0")[0].decode(errors="replace")] = (off, size)
    off, size = ents["isd_config.ini"]
    key = chipkey_decode(flash[off:off + 32])
    region = bytearray(flash[0x4000:])
    sfc(region, 0, len(region), 0, key)
    app_e = region[32:64]
    dcrc, aoff, asize = struct.unpack_from("<HII", app_e, 2)
    app = bytes(region[aoff:aoff + asize])
    return key, app, crc16(app) == dcrc, bytes(flash[:0x4000]) + bytes(region)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    ident, files = unpack(Path(sys.argv[1]).read_bytes())
    out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    print(f"identity {ident}")
    for n, (d, ok) in files.items():
        print(f"file {n}: {len(d)} B, crc {'ok' if ok else 'BAD'}")
    key, app, ok, flash = flash_app(files["flash.bin"][0])
    (out / "flash.bin").write_bytes(flash)
    (out / "ota.bin").write_bytes(files["ota.bin"][0])
    app_t = app.rstrip(b"\xFF")
    (out / "app.bin").write_bytes(app_t)
    print(f"chip key {key:#06x}; app.bin slot {len(app)} B, crc {'ok' if ok else 'BAD'}, {len(app_t)} B without the 0xFF tail")


if __name__ == "__main__":
    main()
