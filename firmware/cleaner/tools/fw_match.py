#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 J0KERPACK
"""fw_match.py OLD.elf NEW_APP.bin OUTDIR: locate the functions (and data objects) of a rebuilt version's ELF in a
newer release's app image that has no symbols, and so find what changed.

  OLD.elf      the rebuilt firmware with symbols (fm1/build/cleaner-mble.elf of the version you have the source of)
  NEW_APP.bin  the newer release's app image (tools/fwsc_unpack.py PKG.fwsc DIR -> DIR/app.bin)
  OUTDIR       match.txt (every symbol: same / shifted / changed / not found, old and new address and size),
               changed.txt (the changed functions and the unmatched stretches of the new image, largest first),
               new.elf (the new image as an ELF with the matched symbols at their new addresses; changed stretches
               named after the function they replace), new.dis (its disassembly with the toolchain's objdump)

The image is .text (flash, 0x2000120) + .ram_text (0x1c00000) + .data, back to back; the new image's boundaries
are found from the old section's first bytes. Matching walks the symbols in address order and keeps the running
offset between old and new: a symbol whose bytes are found unchanged is "same"; one of the same size whose bytes
differ in at most 15 % (pc-relative calls and literal addresses moved by inserted code) "shifted"; else "changed"
(its new extent: up to the next matched symbol). Byte-level only: it does not decompile anything.
(1.19.61) A boot-packed image (fm1-base boot_pack: .ram_text and .data as LZMA records after .text) is unpacked first,
so the matching sees the image as the boot leaves it in RAM.
"""
import lzma
import os
import struct
import subprocess
import sys
from pathlib import Path

TC = Path(os.environ.get("JIELI_TOOLCHAIN", Path.home() / ".jieli/toolchain")) / "pi32v2/bin"


def sections(elf):
    d = Path(elf).read_bytes()
    shoff, = struct.unpack_from("<I", d, 32)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", d, 46)
    sh = [struct.unpack_from("<IIIIIIIIII", d, shoff + i * shentsize) for i in range(shnum)]
    so = sh[shstrndx][4]
    out = {}
    for s in sh:
        name = d[so + s[0]:d.index(b"\0", so + s[0])].decode()
        out[name] = (s[3], d[s[4]:s[4] + s[5]] if s[1] != 8 else b"", s[5])
    return d, out


def symbols(elf):
    r = subprocess.run([str(TC / "nm"), "-S", "-n", str(elf)], capture_output=True, text=True, check=True).stdout
    seen, out = set(), []
    for ln in r.splitlines():
        p = ln.split()
        if len(p) != 4:
            continue
        a, s, t, n = int(p[0], 16), int(p[1], 16), p[2], p[3]
        if s == 0 or (a, s) in seen:
            continue
        seen.add((a, s))
        out.append((a, s, t, n))
    return out


def match_section(name, base, old, new, syms):
    res = []
    delta = 0
    floor = 0                                            # new placement is monotonic: after the last match
    for a, s, t, n in syms:
        if not (base <= a < base + len(old)) or a + s > base + len(old):
            continue
        ob = old[a - base:a - base + s]
        c = a - base + delta
        st = None
        if 0 <= c and new[c:c + s] == ob:
            st = "same"
        elif s >= 12:
            w = 0x10000 if s >= 64 else 0x1000               # short symbols: a near window only (false matches)
            lo, hi = max(floor, c - w), min(len(new), c + w + s)
            i = new.find(ob, lo, hi)
            if i >= 0 and new.find(ob, i + 1, hi) < 0:
                c, st = i, "same"
        if st is None:
            # candidates: the predicted place, and where the first or last 8 bytes occur nearby
            cands = [c]
            if s >= 16:
                lo, hi = max(floor, c - 0x4000), min(len(new), c + 0x4000 + s)
                for k, adj in ((ob[:8], 0), (ob[-8:], s - 8)):
                    i = new.find(k, lo, hi)
                    while i >= 0 and len(cands) < 64:
                        cands.append(i - adj)
                        i = new.find(k, i + 1, hi)
            best = None
            for cc in sorted(set(cands), key=lambda x: abs(x - c)):
                if cc < floor or cc + s > len(new):
                    continue
                diff = sum(1 for x, y in zip(ob, new[cc:cc + s]) if x != y)
                if diff <= 0.15 * s and (best is None or diff < best[0]):
                    best = (diff, cc)
            if best:
                c, st = best[1], "shifted"
        if st and c < floor:
            st = None
        if st:
            delta = c - (a - base)
            floor = c + s
            res.append([n, t, a, s, st, base + c, s])
        else:
            res.append([n, t, a, s, "changed", None, None])
    # a changed symbol's new extent: from the end of the previous matched one to the start of the next matched one
    for i, r in enumerate(res):
        if r[4] != "changed":
            continue
        p = next((x for x in reversed(res[:i]) if x[5] is not None), None)
        q = next((x for x in res[i + 1:] if x[5] is not None), None)
        start = (p[5] + p[6]) if p else base
        end = q[5] if q else base + len(new)
        if p and r[2] > p[2] + p[3]:                     # keep the old gap (alignment) before it
            start += r[2] - (p[2] + p[3])
        r[5], r[6] = start, max(0, end - start)
    return res


def write_elf(path, secs, syms, machine, flags):
    """a minimal ELF32 (no program headers): the sections and a symbol table, for objdump"""
    shstr = b"\0" + b"\0".join(n.encode() for n in [s[0] for s in secs] + [".symtab", ".strtab", ".shstrtab"]) + b"\0"
    def shname(n):
        return shstr.index(b"\0" + n.encode() + b"\0") + 1
    strtab, symtab = bytearray(b"\0"), bytearray(16)
    for n, a, s, idx in syms:
        so = len(strtab); strtab += n.encode() + b"\0"
        symtab += struct.pack("<IIIBBH", so, a, s, 0x12, 0, idx)
    body, hdrs, off = bytearray(), [bytes(40)], 52
    for n, addr, data, fl in secs:
        hdrs.append(struct.pack("<IIIIIIIIII", shname(n), 1, fl, addr, off + len(body), len(data), 0, 0, 2, 0))
        body += data
        body += b"\0" * (-len(body) % 4)
    nsec = len(secs)
    for n, data, typ, link, ent in ((".symtab", symtab, 2, nsec + 2, 16), (".strtab", strtab, 3, 0, 0),
                                    (".shstrtab", shstr, 3, 0, 0)):
        hdrs.append(struct.pack("<IIIIIIIIII", shname(n), typ, 0, 0, off + len(body), len(data), link,
                                1 if typ == 2 else 0, 4, ent))
        body += data
        body += b"\0" * (-len(body) % 4)
    shoff = off + len(body)
    eh = b"\x7fELF\x01\x01\x01" + bytes(9) + struct.pack("<HHIIIIIHHHHHH", 2, machine, 1, secs[0][1], 0, shoff,
                                                          flags, 52, 32, 0, 40, len(hdrs), len(hdrs) - 1)
    Path(path).write_bytes(eh + body + b"".join(hdrs))


BOOT_MAGIC = 0x31414D4C   # (1.19.61) fm1-base tools/boot_pack.py: [magic, packed bytes, raw bytes, 0], the stream
BOOT_FILTERS = [{"id": lzma.FILTER_LZMA1, "lc": 1, "lp": 1, "pb": 1, "dict_size": 1 << 20}]


def boot_unpacked(img):
    """a boot-packed image as plain: .text, then the records' .ram_text and .data back to back (else img itself)"""
    for at in range(0, len(img) - 16, 4):
        magic, n, size, zero = struct.unpack_from("<4I", img, at)
        if magic != BOOT_MAGIC or zero or at + 16 + n > len(img):
            continue
        try:
            secs, p = [], at
            for _ in range(2):            # .ram_text's record, then .data's
                magic, n, size, zero = struct.unpack_from("<4I", img, p)
                if magic != BOOT_MAGIC or zero:
                    raise ValueError
                raw = lzma.decompress(img[p + 16:p + 16 + n], format=lzma.FORMAT_RAW, filters=BOOT_FILTERS)
                if len(raw) != size:
                    raise ValueError
                secs.append(raw)
                p += 16 + n + (-n % 4)
        except (ValueError, lzma.LZMAError, struct.error):
            continue
        print(f"boot-packed image: .ram_text {len(secs[0])} B and .data {len(secs[1])} B unpacked from {p - at} B at {at:#x}")
        return img[:at] + secs[0] + secs[1]
    return img


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    elf, newbin, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    raw, sec = sections(elf)
    machine, = struct.unpack_from("<H", raw, 18); flags, = struct.unpack_from("<I", raw, 36)
    new = boot_unpacked(Path(newbin).read_bytes().rstrip(b"\xFF"))
    t_addr, t_old, _ = sec[".text"]; r_addr, r_old, _ = sec[".ram_text"]; d_addr, d_old, _ = sec[".data"]
    r_off = new.find(r_old[:64]); d_off = new.find(d_old[:64], r_off)
    if r_off < 0 or d_off < 0:
        sys.exit("fw_match: the new image's section boundaries were not found")
    t_new, r_new, d_new = new[:r_off], new[r_off:d_off], new[d_off:]
    print(f"old: .text {len(t_old)} .ram_text {len(r_old)} .data {len(d_old)}")
    print(f"new: .text {len(t_new)} ({len(t_new) - len(t_old):+d}) .ram_text {len(r_new)} ({len(r_new) - len(r_old):+d})"
          f" .data {len(d_new)} ({len(d_new) - len(d_old):+d}){', identical' if d_new == d_old else ''}")
    syms = symbols(elf)
    res = match_section(".text", t_addr, t_old, t_new, syms) + match_section(".ram_text", r_addr, r_old, r_new, syms)
    with open(out / "match.txt", "w") as f:
        f.write("# name type old_addr old_size status new_addr new_size\n")
        for n, t, a, s, st, na, ns in res:
            f.write(f"{n} {t} {a:#x} {s} {st} {na:#x} {ns}\n")
    cnt = {}
    for r in res:
        cnt[r[4]] = cnt.get(r[4], 0) + 1
    ch = sorted((r for r in res if r[4] == "changed"), key=lambda r: -abs(r[6] - r[3]))
    with open(out / "changed.txt", "w") as f:
        f.write("# changed symbols (name type old_size -> new extent, the extent of a run of changed neighbours is shared)\n")
        for n, t, a, s, st, na, ns in ch:
            f.write(f"{n:32s} {t} {s:6d} -> {ns:6d} ({ns - s:+d})  old {a:#x} new {na:#x}\n")
    print("symbols: " + ", ".join(f"{v} {k}" for k, v in sorted(cnt.items())) + f"  (match.txt, changed.txt in {out})")
    ns = [(n if st != "changed" else "CHANGED_" + n, na, ns, 1 if a < r_addr + len(r_old) and a >= r_addr else
           (0 if t_addr <= a else 1)) for n, t, a, s, st, na, ns in res]
    # section index: 1 .text, 2 .ram_text
    ns = [(n, na, sz, 2 if r_addr <= na < r_addr + len(r_new) else 1) for n, na, sz, _ in ns]
    write_elf(out / "new.elf", [(".text", t_addr, t_new, 6), (".ram_text", r_addr, r_new, 7), (".data", d_addr, d_new, 3)],
              ns, machine, flags)
    with open(out / "new.dis", "w") as f:
        subprocess.run([str(TC / "objdump"), "-d", str(out / "new.elf")], stdout=f, check=False)
    print(f"disassembly: {out / 'new.dis'} ({(out / 'new.dis').stat().st_size} B)")


if __name__ == "__main__":
    main()
