# The AnsiScreens hook (src/ansix.s) in a 6502 emulator, against stand-ins
# for Image's display ($C03C), the KERNAL and the RS232 driver's put.
# Run after src/build.sh:
#   python3 test/test_ansi.py
import os, sys, importlib.util
from py65.devices.mpu6502 import MPU
from py65.memory import ObservableMemory

here = os.path.dirname(os.path.abspath(__file__))
build = os.path.join(here, '..', 'build')
xbin = open(os.path.join(build, 'ansix.bin'), 'rb').read()
sym = {}
for l in open(os.path.join(build, 'ansix.lbl')):
    p = l.split()
    if len(p) == 3: sym[p[2].lstrip('.')] = int(p[1], 16)
spec = importlib.util.spec_from_file_location('patch_ansi', os.path.join(here, '..', 'tools', 'patch_ansi.py'))
pa = importlib.util.module_from_spec(spec); spec.loader.exec_module(pa)

ok = True
def check(name, cond, info=''):
    global ok
    print(('OK  ' if cond else 'FAIL'), name, '' if cond else info)
    ok &= bool(cond)

check('patch_ansi.py carries the current build of ansix.s', pa.XCODE == xbin and pa.HOOK == sym['hook'])
check('the hook fits the bank ($C344-$C3FF)', sym['hook'] == 0xc344 and 0xc344 + len(xbin) <= 0xc400)

SENT, ORIG, KCHRIN, KGETIN = 0xfff0, 0xc03c, 0xe100, 0xe200
CHKIN, CHRIN, CHROUT, CLRCHN, PUT = 0xffc6, 0xffcf, 0xffd2, 0xffcc, 0x080c

class Box:
    def __init__(self, data, ansi=True, name=b'0:S.LOGIN 2 80,S,R'):
        m = self.mem = ObservableMemory()
        for i, b in enumerate(xbin): m[0xc344 + i] = b
        m[0x1302] = 0x04 if ansi else 0x01
        for i, b in enumerate(name): m[0x2000 + i] = b
        m[0xb7] = len(name); m[0xbb] = 0x00; m[0xbc] = 0x20
        m[0x0324] = KCHRIN & 255; m[0x0325] = KCHRIN >> 8      # the KERNAL's CHRIN
        m[0x032a] = KGETIN & 255; m[0x032b] = KGETIN >> 8      # ...and GETIN
        self.mpu = MPU(memory=m)
        self.data = bytes(data); self.pos = 0
        self.console = bytearray(); self.sent = bytearray(); self.calls = []
        self.orig = None
        self.reads = 0            # how many bytes Image's display reads
        self.got = bytearray()    # ...and what it gets (through GETIN, as &,2)

    def run(self, pc, a=0, x=0, y=0, sp=0xff):
        m = self.mpu
        m.sp = sp - 2
        self.mem[0x100 + sp - 1] = (SENT - 1) & 255; self.mem[0x100 + sp] = (SENT - 1) >> 8
        m.pc = pc; m.a = a; m.x = x; m.y = y
        n = 0
        while m.pc != SENT:
            if m.pc == ORIG:                          # Image's display: note how
                self.orig = (m.x, m.y)                # it was called, let it read
                keep = (m.sp, m.a, m.x, m.y)          # through GETIN, and return
                for _ in range(self.reads):
                    v = self.mem[0x032a] | self.mem[0x032b] << 8
                    self.got.append(self.run(v, sp=0x80)[0])
                m.sp, m.a, m.x, m.y = keep
                lo = self.mem[0x100 + m.sp + 1]; hi = self.mem[0x100 + m.sp + 2]
                m.sp += 2; m.pc = ((hi << 8) | lo) + 1
                continue
            if m.pc in (CHKIN, CHRIN, CHROUT, CLRCHN, PUT, KCHRIN, KGETIN):
                self.trap(m.pc)
                lo = self.mem[0x100 + m.sp + 1]; hi = self.mem[0x100 + m.sp + 2]
                m.sp += 2; m.pc = ((hi << 8) | lo) + 1
                continue
            m.step(); n += 1
            assert n < 5_000_000, 'did not return'
        return m.a, m.x, m.y

    def trap(self, pc):
        m = self.mpu
        self.calls.append(pc)
        if pc in (CHRIN, KCHRIN, KGETIN):
            if self.pos < len(self.data):
                m.a = self.data[self.pos]; self.pos += 1
            else:
                m.a = 13
            self.mem[0x90] = 0x40 if self.pos >= len(self.data) else 0
        elif pc == CHROUT:
            self.console.append(m.a)
        elif pc == PUT:
            self.sent.append(m.a)
        elif pc == CHKIN:
            assert m.x == 2, 'CHKIN %d' % m.x

art = bytes([0x1b]) + b'[0;1;33m' + bytes(range(0x80, 0x100)) + b'\r\n\x00\xff' + b'\x1b[0m'
b = Box(art)
b.run(sym['hook'], x=2, y=0)
check('ANSI caller, ANSI art: every byte to the driver, untouched', bytes(b.sent) == art, len(b.sent))
check('...Image\'s display not run', b.orig is None)
check('...the console shows the placeholder', bytes(b.console) == b'[ANSI S.LOGIN 2 80]\r', bytes(b.console))
check('...the file read once, through one CHKIN, and the channel cleared',
      b.calls.count(CHKIN) == 1 and b.calls[-1] == CLRCHN)
check('...file number kept for Image', b.mem[0x07f7] == 2)

b = Box(bytes([0x1b]))
b.run(sym['hook'], x=2, y=0)
check('a one-byte file: sent, and done', bytes(b.sent) == b'\x1b' and b.calls[-1] == CLRCHN)

b = Box(art, name=b'S.MENU 2')
b.run(sym['hook'], x=2, y=0)
check('a name without drive or ",s,r": shown as it is', bytes(b.console) == b'[ANSI S.MENU 2]\r', bytes(b.console))

text = b'\x9aWelcome \\c to the board\r'
b = Box(text); b.reads = len(text)
b.run(sym['hook'], x=2, y=0)
check('ANSI caller, a screen that doesn\'t start with ESC: Image\'s display, file 2, Y=0',
      b.orig == (2, 0) and b.sent == bytearray() and b.console == bytearray())
check('...Image\'s reader (GETIN) gets the whole file in order, the byte the hook read first',
      bytes(b.got) == text, bytes(b.got))
check('...the GETIN and CHRIN vectors are the KERNAL\'s again',
      (b.mem[0x032a] | b.mem[0x032b] << 8) == KGETIN and (b.mem[0x0324] | b.mem[0x0325] << 8) == KCHRIN)

b = Box(text); b.reads = 0
b.run(sym['hook'], x=2, y=0)
check('...and so they are when Image reads nothing (the hook is swapped out after &,3)',
      (b.mem[0x032a] | b.mem[0x032b] << 8) == KGETIN)

b = Box(art, ansi=False)
b.run(sym['hook'], x=2, y=0)
check('not an ANSI caller: straight to Image\'s display, nothing read',
      b.orig == (2, 0) and b.pos == 0 and not b.sent)

b = Box(art)
b.run(sym['hook'], x=2, y=5)
check('the slow display (&,3,2,n): Image\'s, nothing read', b.orig == (2, 5) and b.pos == 0)

# the patch tool on stand-ins: "ml 3.0" with the bank's entry jump and
# free space, and i.lo's login line (petcat for that)
import tempfile
ml = bytearray([0x00, 0x6c]) + bytearray(0xa000 - 0x6c00)
e = 0x9c00 - 0x6c00 + 2
ml[e:e + 3] = pa.ENTRY_OLD
out = pa.patch_ml(bytes(ml))
check('ml 3.0: the bank\'s entry jumps to the hook', out[e:e + 3] == bytes([0x4c, 0x44, 0xc3]))
f = 0x9f44 - 0x6c00 + 2
check('...the hook at $9F44 (runs at $C344)', out[f:f + len(xbin)] == xbin)
check('...nothing else changed', sum(1 for i in range(len(ml)) if out[i] != ml[i]) <= len(xbin) + 2)
check('...patched twice: the same', pa.patch_ml(out) == out)
for what, at, v in (('another entry', e, 0x20), ('the space in use', f + 10, 0xea)):
    bad = bytearray(ml); bad[at] = v
    try:
        pa.patch_ml(bytes(bad)); check('ml 3.0 refused: ' + what, False)
    except ValueError:
        check('ml 3.0 refused: ' + what, True)

tmp = tempfile.mkdtemp()
lines = {n: old for n, (old, new) in pa.LOGIN['replace'].items()}
lines[3118] = 'rem next'
pa.tok(lines, os.path.join(tmp, 'i.lo'))
check('i.lo: patched', pa.patch_login(os.path.join(tmp, 'i.lo'), os.path.join(tmp, 'i.lo.out')) == [])
got = pa.detok(os.path.join(tmp, 'i.lo.out'))
check('...the login screen calls the pause, which is for ANSI and C/G callers (not ASCII)',
      'gosub3050:gosub3117:' in got[3116] and got[3117].startswith('on-(nl=.orzz<>.)goto999:') and got[3117].endswith('goto3590'))
check('...the pause logs off on a hang-up or time-out', '(peek(2033)and128)<>128ortr%<1then3508' in got[3590]
      and got[3591].startswith('on-(a=.)goto3590'))
check('...ANSI callers get 80 columns without the question; the others are asked',
      got[3574].startswith('a=1:ifnl<>2then:&"{lblu}Are You in 80') and got[3575].startswith('ll%=40+(40*a):l9%=ll%:poke951'))
lines[3117] = 'rem taken'
pa.tok(lines, os.path.join(tmp, 'i.lo2'))
check('i.lo refused: line 3117 in use', pa.patch_login(os.path.join(tmp, 'i.lo2'), os.path.join(tmp, 'x')) != [])

print('\nall passed' if ok else '\nFAILED')
sys.exit(0 if ok else 1)
