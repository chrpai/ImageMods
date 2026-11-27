#!/usr/bin/env python3
"""Patch Image BBS 3.0's machine language ("ml 3.0").

    python3 tools/patch_ml.py IN_FILE OUT_FILE

IN_FILE is "ml 3.0" as it is on the BBS (a PRG that loads at $6C00).
Each change names the address, the bytes that must be there now, and the
new bytes. If any byte differs (another mod, another version), nothing is
written and the script says which change didn't match.
"""
import sys

PATCHES = [
    # The "\b" text code (\b1, \b3 ...) rings the caller's bell: Image's
    # prompts are full of them. Its handler is LDA #$07 : JMP $A6C7; an RTS
    # in its place makes every \b silent.
    ('no bells from \\b codes', 0xa426, bytes([0xa9, 0x07, 0x4c, 0xc7, 0xa6]), bytes([0x60])),
]


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    data = bytearray(open(sys.argv[1], 'rb').read())
    load = data[0] | data[1] << 8
    problems = []
    for name, addr, old, new in PATCHES:
        off = addr - load + 2
        here = bytes(data[off:off + len(old)])
        if here[:len(new)] == new and here != old:
            print('%s: already patched' % name)
            continue
        if here != old:
            problems.append('%s: $%04X holds %s, expected %s' % (name, addr, here.hex(' '), old.hex(' ')))
    if problems:
        print('not patched:\n  ' + '\n  '.join(problems))
        sys.exit(1)
    for name, addr, old, new in PATCHES:
        off = addr - load + 2
        if bytes(data[off:off + len(old)]) == old:
            data[off:off + len(new)] = new
            print('%s: patched' % name)
    open(sys.argv[2], 'wb').write(data)


if __name__ == '__main__':
    main()
