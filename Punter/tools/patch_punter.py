#!/usr/bin/env python3
"""Patch Image BBS 3.0's Punter module ("++ punter") for the Ultimate Net
driver.

    python3 tools/patch_punter.py IN_FILE OUT_FILE

IN_FILE is "++ punter" as it is on the BBS (2408 bytes at $C000). The
additions (src/punterx.s, built into this script) go after it at $C968,
and three places of the module are pointed at them:

  $C034  before a download, read the whole file into the REU (pscan)
  $C4E3  the block reader takes its bytes from the REU (rchkin, rchrin,
         rreadst); without an REU it reads the disk as before
  $C30F  the input poll asks the driver for a byte and, with the Ultimate
         Net driver, tells it a transfer is waiting (pget)

The Punter protocol itself is Image's, unchanged. Every byte changed is
checked against the stock module first; if any differs (another mod,
another version, already patched), nothing is written.

After a change to src/punterx.s, run src/build.sh and then
    python3 tools/patch_punter.py --update
to put the new build into this script (test/test_punter.py checks that
they match).
"""
import os, sys

LOAD = 0xc000
SIZE = 2408                       # the stock module, without its load address
XADDR = 0xc968                    # where the additions go

# src/punterx.s, built (src/build.sh): 404 bytes at $C968
XCODE = bytes.fromhex(
    "a9008df3caa9558d02dfa9aa8d03dfcd03dfd079a9008df4ca8df5ca8df6ca8d"
    "0adfadfbca8dfacaa9902049caa20220c6ffb059a00020cfff990005c820b7ff"
    "d00998d0f12003ca4c9cc929bfd0412003ca20ccffa9912049caadfacacdfbca"
    "d031a202bdf4ca9df7caa9009df4caca10f2a9fa8d02dfa9ca8d03dfa9808d0a"
    "dfa9018d07df4a8d08dfcef3ca4c85c720ccff68682085c74cc4c1a9008d02df"
    "a9058d03dfa9008d08df8c07df98d003ee08df2033caa9908d01df98f0048cf4"
    "ca60eef5cad003eef6ca60adf4ca8d04dfadf5ca8d05dfadf6ca1869018d06df"
    "60a2fa8e02dfa2ca8e03dfa2008e04df8e05df8e06df8e08dfe88e07df8d01df"
    "602cf3ca30034cc6ff18602cf3ca30034ccfff2033caa9918d01dfeef4cad008"
    "eef5cad003eef6caadfaca18602cf3ca30034cb7ffadf6cacdf9cad00eadf5ca"
    "cdf8cad006adf4cacdf7caa9009002a940090060ad1208c955d013ad1308c94e"
    "d00ca9fd200f08200308384c0908ad9b02cd9c02f01398488a4820e6c78dfaca"
    "68aa68a8adfaca186038600000000000000000a5"
)
ENTRY = {'pget': 51900, 'rreadst': 51861, 'rchrin': 51827, 'rchkin': 51817, 'pscan': 51560}


def jsr(addr):
    return bytes([0x20, addr & 0xff, addr >> 8])


def patches():
    pget = ENTRY['pget']
    poll = jsr(pget) + bytes([0xb0, 0x19,       # BCS $C32D (no byte)
                              0x8d, 0x00, 0x02]) # STA $0200
    poll += bytes([0xea]) * (22 - len(poll))     # NOPs up to $C325
    return [
        # (address, stock bytes, new bytes)
        (0xc034, jsr(0xc785), jsr(ENTRY['pscan'])),
        (0xc4e5, jsr(0xffc6), jsr(ENTRY['rchkin'])),
        (0xc4ea, jsr(0xffcf), jsr(ENTRY['rchrin'])),
        (0xc4f3, jsr(0xffb7), jsr(ENTRY['rreadst'])),
        (0xc30f, bytes.fromhex('ad9b02cd9c02f01698488a4820e6c78d000268aa68a8'), poll),
    ]


def patch(data):
    """data: the PRG (load address first). Returns the patched PRG, or
    raises ValueError saying what didn't match."""
    if len(data) < 2 or (data[0] | data[1] << 8) != LOAD:
        raise ValueError('not a module that loads at $C000')
    if len(data) - 2 != SIZE:
        raise ValueError('%d bytes, the stock module has %d (another version, '
                         'or already patched?)' % (len(data) - 2, SIZE))
    out = bytearray(data)
    for addr, old, new in patches():
        off = addr - LOAD + 2
        if bytes(out[off:off + len(old)]) != old:
            raise ValueError('$%04X: expected %s, found %s' % (
                addr, old.hex(' '), bytes(out[off:off + len(old)]).hex(' ')))
        out[off:off + len(new)] = new
    return bytes(out) + XCODE


def update():
    here = os.path.dirname(os.path.abspath(__file__))
    build = os.path.join(here, '..', 'build')
    blob = open(os.path.join(build, 'punterx.bin'), 'rb').read()
    entry = {}
    for line in open(os.path.join(build, 'punterx.lbl')):
        p = line.split()
        if len(p) == 3 and p[2].lstrip('.') in ENTRY:
            entry[p[2].lstrip('.')] = int(p[1], 16)
    src = open(__file__).read()
    h = blob.hex()
    lines = '\n'.join('    "%s"' % h[i:i + 64] for i in range(0, len(h), 64))
    start = src.index('XCODE = bytes.fromhex(')
    end = src.index('ENTRY = ', start)
    end = src.index('\n', end) + 1
    src = (src[:start] + 'XCODE = bytes.fromhex(\n' + lines + '\n)\nENTRY = %r\n' % entry
           + src[end:])
    src = src.replace(src[src.index('# src/punterx.s, built'):src.index('\nXCODE')],
                      '# src/punterx.s, built (src/build.sh): %d bytes at $C968' % len(blob))
    open(__file__, 'w').write(src)
    print('updated: %d bytes' % len(blob))


def main():
    if sys.argv[1:] == ['--update']:
        update()
        return
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    try:
        out = patch(open(sys.argv[1], 'rb').read())
    except ValueError as e:
        print('%s: %s; nothing written' % (sys.argv[1], e))
        sys.exit(1)
    open(sys.argv[2], 'wb').write(out)
    print('%s: patched (%d bytes)' % (sys.argv[2], len(out) - 2))


if __name__ == '__main__':
    main()
