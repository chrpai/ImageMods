#!/usr/bin/env python3
"""AutoBoot: the C64 Ultimate boots straight into Image BBS.

    python3 tools/patch_autoboot.py IN_KERNAL OUT_KERNAL

IN_KERNAL is the HyperSpeed KERNAL u64hskernal931v4.bin (8192 bytes). The
patch (src/autoboot.s, built into this script) goes into its free space at
$FB18-$FC56, and the end of its reset routine ($FCFF, JMP ($A000)) jumps
there. Load OUT_KERNAL as the KERNAL ROM on the C64 Ultimate.

At power-on or reset: "IMAGE BBS AUTOSTART" and a 10-second countdown.
RETURN boots Image at once, any other key goes to BASIC, and when the
countdown runs out Image boots: LOAD"IMAGE 3.0",8,1 and RUN.

This KERNAL is a modified HyperSpeed KERNAL whose origin isn't documented,
so the script only patches that exact file (checked by its SHA-256), and
checks the free space and the reset jump too. Nothing is written
otherwise.

After a change to src/autoboot.s, run src/build.sh and then
    python3 tools/patch_autoboot.py --update
to put the new build into this script (the test checks they match).
"""
import hashlib, os, sys

STOCK_SHA256 = 'e5e49cd3b503f2c36a73da337121c6b65f79c00f2c8398a98f5a7c625aae6d45'
# what the stock file patched with this build gives
RESULT_SHA256 = 'f1fbdb40939532b57d75e895bb7f50e823073a29a223fb8a9ddc3d048944ad71'
# the earlier build (u64hskernal931v4_imageboot_v3_countdown10.bin), which
# left its loader's code at $02A7, Image's typed-ahead key buffer: Image then
# fed itself garbage keys after boot, which cut screens short. Patching that
# file puts the stock bytes back first.
OLD_SHA256 = 'd84b1f9b2e3d186a058f301072257caf1ea7da26b7b6fd890c9514ce07e192af'
BASE = 0xe000
XADDR = 0xfb18                    # free space ($33 filler) up to $FC56
FREE = 0xfc57 - XADDR
RESET_JMP = 0xfcff                # end of the reset routine

# src/autoboot.s, built (src/build.sh): %d bytes at $FB18
XCODE = bytes.fromhex(
    "2053e420bfe3a2fb9aa200bd9ffbf00620d2ffe8d0f5a90a85fea5fea220c90a"
    "9004a231e90a488a20d2ff6818693020d2ffa99d20d2ffa99d20d2ff2072fbb0"
    "16c6fed0d5a25cbdfafb9da702ca10f7a90885ba4ca7024c94e3a93caea602f0"
    "02a93285fca5a285fd20e4ffd00ea5a2c5fdf0f585fdc6fcd0ef1860c90df002"
    "386068684c5dfb93494d41474520424253204155544f53544152540d0d505245"
    "53532052455455524e20544f20424f4f54204e4f570d505245535320414e5920"
    "4f54484552204b455920464f522042415349430d0d5354415254494e4720494e"
    "2000a9838d0203a9a48d0303a9008d20d08d21d0a9932016e72090ffa909a2e1"
    "a00220bdffa90185b9a90020d5ff2033a5a9008da7022071a84caea7494d4147"
    "4520332e30000000000000000000000000000000000000000000008be3a702"
)


def patch(data, check_sha=True):
    """data: the KERNAL. Returns the patched KERNAL, or raises ValueError
    saying what didn't match."""
    if len(data) != 8192:
        raise ValueError('%d bytes, a KERNAL has 8192' % len(data))
    if check_sha and hashlib.sha256(data).hexdigest() == OLD_SHA256:
        old = bytearray(data)                 # the earlier build: unpatch it
        old[XADDR - BASE:XADDR - BASE + 319] = bytes([0x33]) * 319
        old[RESET_JMP - BASE:RESET_JMP - BASE + 3] = bytes([0x6c, 0x00, 0xa0])
        data = bytes(old)
    if check_sha and hashlib.sha256(data).hexdigest() != STOCK_SHA256:
        if hashlib.sha256(data).hexdigest() == RESULT_SHA256:
            raise ValueError('already patched')
        raise ValueError('not u64hskernal931v4.bin (SHA-256 differs)')
    if len(XCODE) > FREE:
        raise ValueError('the patch is %d bytes, the free space %d' % (len(XCODE), FREE))
    out = bytearray(data)
    off = XADDR - BASE
    if bytes(out[off:off + len(XCODE)]) != bytes([0x33]) * len(XCODE):
        raise ValueError('$FB18-$%04X is not free ($33 filler)' % (XADDR + len(XCODE) - 1))
    j = RESET_JMP - BASE
    if bytes(out[j:j + 3]) != bytes([0x6c, 0x00, 0xa0]):
        raise ValueError('$FCFF is %s, expected JMP ($A000) (6c 00 a0)' % out[j:j + 3].hex(' '))
    out[off:off + len(XCODE)] = XCODE
    out[j:j + 3] = bytes([0x4c, XADDR & 0xff, XADDR >> 8])     # JMP $FB18
    return bytes(out)


def update():
    here = os.path.dirname(os.path.abspath(__file__))
    blob = open(os.path.join(here, '..', 'build', 'autoboot.bin'), 'rb').read()
    src = open(__file__).read()
    h = blob.hex()
    lines = '\n'.join('    "%s"' % h[i:i + 64] for i in range(0, len(h), 64))
    start = src.index('XCODE = bytes.fromhex(')
    end = src.index('\n)\n', start) + 3
    src = src[:start] + 'XCODE = bytes.fromhex(\n' + lines + '\n)\n' + src[end:]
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
    same = hashlib.sha256(out).hexdigest() == RESULT_SHA256
    print('%s: patched%s' % (sys.argv[2], '' if same else ' (a changed autoboot.s)'))


if __name__ == '__main__':
    main()
