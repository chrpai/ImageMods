"""Tests the "++ zmodem" loader stub (src/zstub.s) in a 6502 emulator, with
the Kernal, the RS232 driver and BASIC's variable table stubbed as Image has
them when line 28 of im has just loaded the module (dr$ set, line 5 has
already reused a$). The stub must pick ++ ZMODEM.NET or ++ ZMODEM.SW from
the driver, load it exactly as ml 3.0's & function 7 does, over itself, and
jump to $C000 with the X and Y the call came with.

    python3 test/test_stub.py        (needs py65; build with src/build.sh first)
"""
import os, sys, random
from py65.devices.mpu6502 import MPU
from py65.memory import ObservableMemory

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src')
CARRY = 1
RET = 0xfff0

def prg(name):
    d = open(os.path.join(SRC, name), 'rb').read()
    return d[0] | d[1] << 8, d[2:]

STUB = prg('zmodem.prg')
random.seed(7)
# stand-ins for the two modules: full size, so loading them overwrites the whole stub
FILES = {b'++ ZMODEM.SW': bytes(random.randrange(256) for _ in range(2800)),
         b'++ ZMODEM.NET': bytes(random.randrange(256) for _ in range(2800))}

def var(name, data):
    return bytes(name) + bytes(data).ljust(5, b'\0')

def run(driver, dr=b'10:', x=4, y=1, files=FILES, dev=8, vars_before=True, decoy=True):
    mem = ObservableMemory(); m = MPU(memory=mem)
    stray = []
    allowed = set(range(0x100, 0x200)) | set(range(0x200, 0x259)) | {0xb0, 0xb1, 0xb2, 0xb3} \
        | set(range(0xc000, 0xcb00))
    for i, b in enumerate(STUB[1]): mem[STUB[0] + i] = b
    for i in range(0x200, 0x259): mem[i] = random.randrange(256)   # BASIC's input buffer
    # BASIC's simple variables at $3000 (7 bytes each), strings' text at $3400
    v = b''
    if vars_before:
        v += var((0x41, 0x80), (7, 0x00, 0x34))            # a$ (reused by line 5)
        v += var((0x4d, 0xcc), (9, 0x20, 0x34))            # ml$
        v += var((0xc4, 0xd6), (0, dev))                   # dv%
    if decoy:
        v += var((0x44, 0x52), (0x81, 0, 0, 0, 0))         # dr (a float, not dr$)
        v += var((0x45, 0xd2), (3, 0x30, 0x34))            # "ER$"
    if dr is not None:
        v += var((0x44, 0xd2), (len(dr), 0x40, 0x34))      # dr$
        for i, c in enumerate(dr): mem[0x3440 + i] = c
    v += var((0x53, 0xcb), (2, 0x50, 0x34))                # a variable after dr$
    for i, c in enumerate(v): mem[0x3000 + i] = c
    mem[0x2d], mem[0x2e] = 0x00, 0x30
    mem[0x2f], mem[0x30] = len(v) & 255, 0x30 + (len(v) >> 8)
    mem[0x7f7] = dev
    for i, c in enumerate(driver): mem[0x812 + i] = c
    mem[0x1fe], mem[0x1ff] = 0xef, 0xff                    # return to $fff0
    mem.subscribe_to_write([a for a in range(0x10000) if a not in allowed],
                           lambda a, v: stray.append(a))   # from here on: the stub's own writes
    m.sp = 0xfd; m.pc = STUB[0]; m.x = x; m.y = y; m.a = 0
    log = []; st = dict(name=None, lfs=None, loaded=None, off=False, on=False, order=[])
    def rts():
        lo = mem[0x100 + ((m.sp + 1) & 255)]; hi = mem[0x100 + ((m.sp + 2) & 255)]
        m.sp = (m.sp + 2) & 255; m.pc = ((hi << 8 | lo) + 1) & 0xffff
    n = 0
    while m.pc != RET:
        pc = m.pc
        if pc == 0xff90: st['order'].append('msg'); st['msg'] = m.a; rts(); continue
        if pc == 0xffba: st['order'].append('lfs'); st['lfs'] = (m.a, m.x, m.y); rts(); continue
        if pc == 0xffbd:
            st['order'].append('nam'); a = m.x | m.y << 8
            st['name'] = bytes(mem[a + i] for i in range(m.a)); rts(); continue
        if pc == 0x0806: st['order'].append('off'); rts(); continue
        if pc == 0x0803:
            st['order'].append('on'); c = m.p & CARRY; rts(); m.p = m.p & ~CARRY | c; continue
        if pc == 0xffd5:
            st['order'].append('load'); assert m.a == 0
            data = files.get(st['name'].split(b':')[-1])   # the drive prefix selects the partition
            if data is None: m.p |= CARRY
            else:
                a = m.x | m.y << 8; st['loaded'] = (a, st['name'])
                for i, b in enumerate(data): mem[a + i] = b
                m.p &= ~CARRY
            rts(); continue
        if pc == 0xc000 and st['loaded']:
            st['jump'] = (m.x, m.y); return st, mem, stray
        m.step(); n += 1
        assert n < 20000, 'runaway at %04x' % m.pc
    st['jump'] = None
    return st, mem, stray

fails = 0
def check(what, ok):
    global fails
    print(('PASS' if ok else 'FAIL'), what)
    if not ok: fails += 1

ORDER = ['msg', 'lfs', 'nam', 'off', 'load', 'on']
for label, drv, want in (('Ultimate Net driver', b'UN', b'++ ZMODEM.NET'),
                         ('SwiftLink driver', b'\x4c\x00', b'++ ZMODEM.SW'),
                         ('no driver data', b'\x00\x00', b'++ ZMODEM.SW'),
                         ('"U" alone is not the net driver', b'UX', b'++ ZMODEM.SW')):
    st, mem, stray = run(drv, dr=b'10:', x=4, y=1)
    check(label + ': loads ' + want.decode(), st['name'] == b'10:' + want)
    check(label + ': same calls and order as ml 3.0 (setmsg 0, setlfs 1,dev,0, setnam, driver off, load, driver on)',
          st['order'] == ORDER and st['msg'] == 0 and st['lfs'] == (1, 8, 0))
    check(label + ': loads at $C000 over the stub', st['loaded'] == (0xc000, b'10:' + want))
    check(label + ': the whole module is in place, stub gone',
          bytes(mem[0xc000 + i] for i in range(2800)) == FILES[want])
    check(label + ': jumps to $C000 with the same X and Y', st['jump'] == (4, 1))
    check(label + ': writes nothing outside $0200-$0258, $B0-$B3 and $C000-$CAFF', not stray)

for dr in (b'5:', b'1:', b'12:', b''):
    st, mem, stray = run(b'UN', dr=dr)
    check('dr$ = "%s" gives the name "%s"' % (dr.decode(), (dr + b'++ ZMODEM.NET').decode()),
          st['name'] == dr + b'++ ZMODEM.NET')
st, mem, stray = run(b'UN', dr=None)
check('no dr$ in the variable table: no prefix', st['name'] == b'++ ZMODEM.NET' and st['jump'] == (4, 1))
st, mem, stray = run(b'UN', dr=None, vars_before=False, decoy=False)
check('almost empty variable table', st['name'] == b'++ ZMODEM.NET')
st, mem, stray = run(b'UN', dr=b'123456:')
check('an over-long dr$ is cut to 4 characters', st['name'] == b'1234++ ZMODEM.NET')
st, mem, stray = run(b'UN', dr=b'10:', vars_before=False)
check('dr$ is found when it is the first variable', st['name'] == b'10:++ ZMODEM.NET')

for x, y in ((0, 0), (3, 255), (255, 7), (16, 4)):
    st, mem, stray = run(b'UN', x=x, y=y)
    check('X=%d Y=%d come back unchanged' % (x, y), st['jump'] == (x, y))
for dev in (8, 9, 10, 11):
    st, mem, stray = run(b'UN', dev=dev)
    check('device %d from $07F7' % dev, st['lfs'] == (1, dev, 0))

# the file is missing: back to the caller with the stub intact, driver re-enabled
st, mem, stray = run(b'UN', files={})
check('missing file: returns to the caller, driver enabled again', st['jump'] is None and st['order'][-1] == 'on')
check('missing file: the stub is still at $C000', bytes(mem[STUB[0] + i] for i in range(len(STUB[1]))) == STUB[1])

print('%d failed' % fails if fails else 'all passed')
sys.exit(1 if fails else 0)
