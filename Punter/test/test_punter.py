# The Punter additions (src/punterx.s, applied by tools/patch_punter.py) in
# a 6502 emulator: the REU cache for downloads, and the input poll with the
# Ultimate Net driver (the real driver, against the fake UCI of
# ../UltimateNet/test/test_netdrv.py). Run after src/build.sh here and
# ../UltimateNet/src/build.sh:
#   python3 test/test_punter.py
# The Punter protocol itself is Image's own code and isn't run here.
import os, sys, random, importlib.util

here = os.path.dirname(os.path.abspath(__file__))
build = os.path.join(here, '..', 'build')

# the driver harness (everything in test_netdrv.py before its tests)
netdrv_test = os.path.join(here, '..', '..', 'UltimateNet', 'test', 'test_netdrv.py')
src = open(netdrv_test).read()
H = {'__file__': netdrv_test, '__name__': 'harness'}
exec(compile(src[:src.index('# BASIC still ends at $A000')], 'test_netdrv.py', 'exec'), H)
FakeNet, C64, booted, linked, check = H['FakeNet'], H['C64'], H['booted'], H['linked'], H['check']

spec = importlib.util.spec_from_file_location('patch_punter', os.path.join(here, '..', 'tools', 'patch_punter.py'))
pp = importlib.util.module_from_spec(spec); spec.loader.exec_module(pp)

xsym = {}
for l in open(os.path.join(build, 'punterx.lbl')):
    p = l.split()
    if len(p) == 3:
        xsym[p[2].lstrip('.')] = int(p[1], 16)
xbin = open(os.path.join(build, 'punterx.bin'), 'rb').read()

check('patch_punter.py carries the current build of punterx.s',
      pp.XCODE == xbin and all(pp.ENTRY[k] == xsym[k] for k in pp.ENTRY))

# a stand-in for the stock module: right size, the stock bytes at the
# places the patch checks
stock = bytearray([0x00, 0xc0]) + bytearray(pp.SIZE)
for addr, old, new in pp.patches():
    stock[addr - 0xc000 + 2:addr - 0xc000 + 2 + len(old)] = old
patched = pp.patch(bytes(stock))
check('patch: the additions land at $C968', patched[2 + pp.SIZE:] == xbin and 0xc968 + len(xbin) <= 0xcb00)
check('patch: $C034 calls pscan', patched[2 + 0x34:2 + 0x37] == pp.jsr(xsym['pscan']))
check('patch: the poll branches to $C32D when there is no byte',
      patched[2 + 0x312] == 0xb0 and 0xc314 + patched[2 + 0x313] == 0xc32d)
bad = bytearray(stock); bad[2 + 0x4ea] = 0xea
try:
    pp.patch(bytes(bad)); check('patch: refuses a changed module', False)
except ValueError:
    check('patch: refuses a changed module', True)

# ---------------------------------------------------------------------------
# REU cache: pscan reads file 2 through the KERNAL into the REU, then the
# block reader gets the same bytes and EOI from rchrin / rreadst.

SENT = 0xfff0
CHKIN, CHRIN, READST, CLRCHN = 0xffc6, 0xffcf, 0xffb7, 0xffcc


class Box(C64):
    """A C64 with the additions at $C968, an REU of reu_kb KB (0: none) and
    a disk file on logical file 2, read through KERNAL traps"""
    def __init__(self, data, reu_kb=16384):
        net = FakeNet(); net.reu = reu_kb > 0
        C64.__init__(self, net)
        if reu_kb:
            self.reu = bytearray(reu_kb * 1024)
        m = self.mem
        for i, b in enumerate(xbin):
            m[0xc968 + i] = b
        m[0xc034] = 0x20; m[0xc035] = xsym['pscan'] & 255; m[0xc036] = xsym['pscan'] >> 8
        m[0xc037] = 0x60                      # (then back to the caller)
        self.data = bytes(data); self.pos = 0; self.st = 0; self.chkins = 0
        self.reached = set()
        self.traps = {CHKIN, CHRIN, READST, CLRCHN, 0xc785, 0xc1c4}

    def run(self, addr, a=0, x=0, y=0):
        m = self.m
        m.sp = 0xfd
        self.mem[0x1fe] = (SENT - 1) & 255; self.mem[0x1ff] = (SENT - 1) >> 8
        m.pc = addr; m.a = a; m.x = x; m.y = y
        n = 0
        while m.pc != SENT:
            if m.pc in self.traps:
                self.trap(m.pc)
                lo = self.mem[0x100 + m.sp + 1]; hi = self.mem[0x100 + m.sp + 2]
                m.sp += 2; m.pc = ((hi << 8) | lo) + 1
                continue
            m.step(); n += 1
            assert n < 50_000_000, 'did not return'
        return m.a, m.x, m.y, m.p & 1

    def trap(self, pc):
        m = self.m
        self.reached.add(pc)
        if pc == CHKIN:
            assert m.x == 2; self.chkins += 1; m.p &= ~1
        elif pc == CHRIN:
            if self.pos < len(self.data):
                m.a = self.data[self.pos]; self.pos += 1
            else:
                m.a = 13
            self.st = 0x40 if self.pos >= len(self.data) else 0
        elif pc == READST:
            m.a = self.st
            m.p = (m.p & ~2) | (2 if m.a == 0 else 0)


def read_back(b):
    """read the file the way the block reader does: CHRIN, then READST,
    until EOI"""
    out = bytearray()
    b.run(xsym['rchkin'], x=2)
    while True:
        a, x, y, c = b.run(xsym['rchrin'], x=0x55, y=0x66)
        assert (x, y) == (0x55, 0x66), 'rchrin: X/Y not kept'
        out.append(a)
        st, _, _, _ = b.run(xsym['rreadst'])
        if st & 0x40: break
        assert len(out) <= len(b.data) + 1, 'no EOI'
    return bytes(out)


random.seed(7)
for size in (1, 2, 255, 256, 257, 511, 512, 1000, 65535, 65536, 70000):
    data = bytes(random.randrange(256) for _ in range(size))
    b = Box(data)
    b.run(0xc034)
    ok = b.mem[xsym['cache']] == 0xff and b.pos == size
    got = read_back(b) if ok else b''
    check('REU cache, %d bytes: read once, same bytes back, EOI on the last' % size,
          ok and got == data and b.pos == size, (b.mem[xsym['cache']], b.pos, len(got)))

# reading across 512K and a 64K bank: the C64 Ultimate's REU address
# counter wraps at 512K, so every transfer sets the full REU address
b = Box(b'x')
b.run(0xc034)
start = 0x80000 - 0x10000 - 5             # 5 bytes before REU address 512K
blob = bytes(random.randrange(256) for _ in range(12))
for i, v in enumerate(blob): b.reu[0x10000 + start + i] = v
r = xsym['rpos']; f = xsym['fsz']
for i in range(3):
    b.mem[r + i] = (start >> (8 * i)) & 255
    b.mem[f + i] = ((start + 12) >> (8 * i)) & 255
got = bytearray(); adrs = []
for _ in range(12):
    a, x, y, cf = b.run(xsym['rchrin'])
    adrs.append(b.mem[0xdf04] | b.mem[0xdf05] << 8 | b.mem[0xdf06] << 16)
    got.append(a)
check('reads across 512K: the right bytes', bytes(got) == blob)
check('...each from its own REU address', adrs == [0x10000 + start + i + 1 for i in range(12)], [hex(v) for v in adrs[:3]])

# a second file (batch): the cache starts over
b.data = b'second file'; b.pos = 0
b.run(0xc034)
check('next file in a batch: cached anew', read_back(b) == b'second file')

# no REU: nothing read ahead; the block reader goes to the KERNAL
b = Box(b'plain disk read', reu_kb=0)
b.run(0xc034)
check('no REU: no read ahead', b.mem[xsym['cache']] == 0 and b.pos == 0 and b.chkins == 0)
got = read_back(b)
check('...the KERNAL reads it as before', got == b'plain disk read' and b.chkins == 1)

# the file is bigger than the REU: nothing is sent, the transfer ends
data = bytes(random.randrange(256) for _ in range(200 * 1024))
b = Box(data, reu_kb=128)
b.run(0xc034)
check('file bigger than the REU: transfer ended, nothing cached',
      b.mem[xsym['cache']] == 0 and 0xc1c4 in b.reached)

# ---------------------------------------------------------------------------
# the input poll (pget) with the Ultimate Net driver: a short code is read
# as soon as it's there, with no driver tick; X and Y are kept


def with_x(c):
    for i, v in enumerate(xbin):
        c.mem[0xc968 + i] = v
    return c


net, c = linked()
with_x(c)
reads = len(net.reads)
a, x, y, cf = c.call(xsym['pget'], 0, 0x11, 0x22)
check('pget, nothing there: C=1, X/Y kept', cf == 1 and (x, y) == (0x11, 0x22))
net.remote = list(b'ACK')
got = b''
for _ in range(10):                       # polls only, no ticks
    a, x, y, cf = c.call(xsym['pget'], 0, 0x11, 0x22)
    assert (x, y) == (0x11, 0x22)
    if not cf: got += bytes([a])
check('pget: a handshake code is read without waiting for a tick', got == b'ACK', got)
check('...the driver reads on demand while the transfer polls', len(net.reads) > reads)

# another driver (not "UN" at $0812): as Image's Punter did, through &,4
net, c = linked()
with_x(c)
c.mem[0x0812] = 0
c.mem[0xc7e6] = 0xa9; c.mem[0xc7e7] = 0x5a; c.mem[0xc7e8] = 0x60   # &,4: LDA #$5A
c.mem[0x029b] = 3; c.mem[0x029c] = 3
a, x, y, cf = c.call(xsym['pget'], 0, 0x11, 0x22)
check('other driver, ring empty: C=1', cf == 1)
c.mem[0x029b] = 4
a, x, y, cf = c.call(xsym['pget'], 0, 0x11, 0x22)
check('other driver, a byte: &,4 gives it, X/Y kept', cf == 0 and a == 0x5a and (x, y) == (0x11, 0x22))

print('\nall passed' if H['ok'] else '\nFAILED')
sys.exit(0 if H['ok'] else 1)
